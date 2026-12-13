import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dependencies import get_llm, get_repository
from app.main import app, handler
from app.models.enums import SessionStatus
from app.repositories.sessions_repo import SessionRepository, user_pk
from app.services.bedrock_client import BedrockError
from tests.helpers import QUESTION, FakeLLM, api_gateway_event

VALID_BODY = {"role": "Backend", "level": "Senior", "interview_type": "diseno_sistemas"}


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def repo(table):
    return SessionRepository(table, ttl_days=30)


@pytest.fixture
def client(repo, llm):
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=True)
    yield TestClient(app)
    app.dependency_overrides.clear()


def stored_items(table, user_id):
    return table.query(
        KeyConditionExpression="PK = :pk", ExpressionAttributeValues={":pk": user_pk(user_id)}
    )["Items"]


def test_crear_sesion_devuelve_id_y_pregunta(client, llm):
    response = client.post("/sessions", json=VALID_BODY)

    assert response.status_code == 201
    body = response.json()
    assert body["question"] == QUESTION
    assert body["session_id"]
    assert body["question_number"] == 1
    assert body["total_questions"] == 1
    assert set(body) == {"session_id", "question", "question_number", "total_questions"}
    system, user = llm.calls[0]
    assert "entrevistador técnico" in system
    assert "Backend" in user and "Senior" in user


def test_la_sesion_y_el_turno_se_persisten_con_metadatos(client, repo):
    session_id = client.post("/sessions", json=VALID_BODY).json()["session_id"]

    detail = repo.get_detail("dev-user", session_id)
    assert detail.session.status is SessionStatus.QUESTION_ASKED
    assert detail.session.role.value == "Backend"
    assert detail.session.language.value == "es"
    turn = detail.turns[0]
    assert turn.text == QUESTION
    assert turn.model_id == "us.amazon.nova-lite-v1:0"
    assert turn.prompt_version == "question-v1"
    assert (turn.input_tokens, turn.output_tokens, turn.latency_ms) == (80, 30, 700)
    assert "Senior" in turn.prompt


@pytest.mark.parametrize(
    "override",
    [
        {"role": "Chef"},
        {"level": "Principal"},
        {"interview_type": "oral"},
        {"language": "fr"},
    ],
)
def test_entradas_invalidas_dan_422_sin_llamar_a_bedrock(client, llm, override):
    response = client.post("/sessions", json={**VALID_BODY, **override})
    assert response.status_code == 422
    assert llm.calls == []


def test_faltan_campos_da_422(client, llm):
    assert client.post("/sessions", json={"role": "Backend"}).status_code == 422
    assert llm.calls == []


def test_el_cliente_no_puede_fijar_el_usuario_en_el_cuerpo(client, llm):
    response = client.post("/sessions", json={**VALID_BODY, "user_id": "otro"})
    assert response.status_code == 422
    assert llm.calls == []


def test_fallo_de_bedrock_da_502_generico_y_no_guarda_nada(client, llm, table):
    llm.error = BedrockError("detalle interno sensible")
    response = client.post("/sessions", json=VALID_BODY)

    assert response.status_code == 502
    assert "sensible" not in response.text
    items = stored_items(table, "dev-user")
    assert [i for i in items if i["SK"].startswith("SESSION#")] == []  # no se guardó la sesión
    # El intento sí cuenta para el límite horario, para acotar el gasto (RS4).
    assert [i["SK"][:5] for i in items] == ["RATE#"]


def test_sin_identidad_da_403_y_no_llama_a_bedrock(repo, llm):
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    try:
        response = TestClient(app).post("/sessions", json=VALID_BODY)
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403
    assert llm.calls == []


def test_identidad_e_ip_salen_del_evento_de_api_gateway(repo, llm, table):
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    event = api_gateway_event(
        "POST",
        "/sessions",
        VALID_BODY,
        {
            "cognitoIdentityId": "us-east-2:abc-123",
            "sourceIp": "198.51.100.23",
            "userAgent": "Mozilla/5.0 test",
        },
        headers={"x-user-id": "suplantado"},
    )
    try:
        result = handler(event, None)
    finally:
        app.dependency_overrides.clear()

    assert result["statusCode"] == 201
    session_id = json.loads(result["body"])["session_id"]
    meta = repo.get_session("us-east-2:abc-123", session_id)
    assert meta.user_id == "us-east-2:abc-123"
    assert meta.source_ip == "198.51.100.23"
    assert meta.user_agent == "Mozilla/5.0 test"
    # La cabecera x-user-id enviada por el cliente se ignora.
    assert stored_items(table, "suplantado") == []


def test_evento_sin_cognito_identity_id_da_403(repo, llm):
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    event = api_gateway_event("POST", "/sessions", VALID_BODY, {"sourceIp": "198.51.100.23"})
    try:
        result = handler(event, None)
    finally:
        app.dependency_overrides.clear()
    assert result["statusCode"] == 403
    assert llm.calls == []


def test_num_questions_5_se_guarda_y_se_devuelve(client, repo):
    body = client.post("/sessions", json={**VALID_BODY, "num_questions": 5}).json()

    assert (body["question_number"], body["total_questions"]) == (1, 5)
    session = repo.get_session("dev-user", body["session_id"])
    assert session.num_questions == 5
    assert session.current_question == 1


def test_num_questions_por_defecto_es_1(client, repo):
    body = client.post("/sessions", json=VALID_BODY).json()
    assert repo.get_session("dev-user", body["session_id"]).num_questions == 1


@pytest.mark.parametrize("value", [0, 2, 3, 4, 6, 10, -1, "5", 5.0, True, None])
def test_num_questions_invalido_da_422_sin_llamar_a_bedrock(client, llm, value):
    response = client.post("/sessions", json={**VALID_BODY, "num_questions": value})
    assert response.status_code == 422
    assert llm.calls == []


def test_la_pregunta_generada_pierde_las_comillas_envolventes(client, llm, repo):
    llm.text = '"¿Qué es la idempotencia?"'
    body = client.post("/sessions", json=VALID_BODY).json()
    assert body["question"] == "¿Qué es la idempotencia?"
    turn = repo.get_detail("dev-user", body["session_id"]).turns[0]
    assert turn.text == "¿Qué es la idempotencia?"
