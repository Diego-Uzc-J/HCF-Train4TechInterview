import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dependencies import get_evaluation_llm, get_llm, get_repository
from app.main import app, handler
from app.models.domain import Evaluation, EvaluationMetadata, SessionConfig, Turn
from app.models.enums import TurnType
from app.repositories.sessions_repo import SessionRepository
from tests.helpers import FakeLLM, api_gateway_event

USER = "dev-user"
OTHER = "us-east-2:otro"
SECRETS = ["SECRET-PROMPT", "secret-model", "SECRET-IP", "SECRET-UA", "SECRET-GUARDRAIL"]
SUMMARY_KEYS = {
    "session_id", "status", "role", "level", "interview_type", "language",
    "num_questions", "current_question", "created_at", "updated_at",
}
T0 = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def tick(self):
        self.now += timedelta(minutes=1)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(table, clock):
    return SessionRepository(table, ttl_days=30, clock=clock)


@pytest.fixture
def client(repo):
    llm = FakeLLM()
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_llm] = lambda: llm
    app.dependency_overrides[get_evaluation_llm] = lambda: llm
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=True)
    yield TestClient(app)
    app.dependency_overrides.clear()


def model_turn(turn_type, text):
    """Turno con todos los metadatos internos, que la API no debe exponer."""
    return Turn(
        type=turn_type, text=text, prompt="SECRET-PROMPT", prompt_version="v-secret",
        model_id="secret-model", input_tokens=111, output_tokens=222, latency_ms=333,
        guardrail_result={"note": "SECRET-GUARDRAIL"},
    )


def start(repo, user=USER, num_questions=5):
    config = SessionConfig(
        role="Backend", level="Senior", interview_type="coding", num_questions=num_questions
    )
    return repo.create_session(
        user, config, model_turn(TurnType.QUESTION, "Pregunta 1"),
        source_ip="SECRET-IP", user_agent="SECRET-UA",
    ).session_id


def play(repo, sid, k, user=USER, last=False):
    repo.record_followup(
        user, sid, Turn(type=TurnType.ANSWER, text=f"Respuesta {k}"),
        model_turn(TurnType.FOLLOW_UP, f"Repregunta {k}"), question_index=k,
    )
    final = Turn(type=TurnType.FOLLOWUP_ANSWER, text=f"Respuesta final {k}")
    if last:
        c = {"score": 8, "feedback": "Bien."}
        repo.complete_session(
            user, sid, final,
            Evaluation(claridad=c, complejidad=c, casos_borde=c, comunicacion=c, resumen="ok"),
            question_index=k,
            metadata=EvaluationMetadata(
                model_id="secret-model", prompt_version="v", input_tokens=1, output_tokens=1,
                latency_ms=1,
            ),
        )
    else:
        repo.advance_to_next_question(
            user, sid, final, model_turn(TurnType.QUESTION, f"Pregunta {k + 1}"), question_index=k
        )


def _keys(value):
    """Todas las claves de un JSON, a cualquier profundidad."""
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _keys(inner)


FORBIDDEN_KEYS = {
    "source_ip", "user_agent", "user_id", "prompt", "prompt_version", "model_id",
    "input_tokens", "output_tokens", "latency_ms", "guardrail_result", "gsi1pk", "gsi1sk",
    "ttl", "PK", "SK", "item_type", "attempts",
}


def assert_no_leaks(response):
    for secret in SECRETS:
        assert secret not in response.text
    assert FORBIDDEN_KEYS.isdisjoint(_keys(response.json()))
    assert USER not in response.text and OTHER not in response.text


# ---------- GET /sessions ----------


def test_historial_vacio(client):
    response = client.get("/sessions")
    assert response.status_code == 200
    assert response.json() == {"sessions": []}


def test_historial_ordenado_con_estado_y_progreso(client, repo, clock):
    first = start(repo)
    play(repo, first, 1)
    clock.tick()
    second = start(repo, num_questions=1)
    clock.tick()
    third = start(repo)

    response = client.get("/sessions")

    assert response.status_code == 200
    sessions = response.json()["sessions"]
    assert [s["session_id"] for s in sessions] == [third, second, first]
    assert all(set(s) == SUMMARY_KEYS for s in sessions)
    by_id = {s["session_id"]: s for s in sessions}
    assert (by_id[first]["current_question"], by_id[first]["num_questions"]) == (2, 5)
    assert by_id[first]["status"] == "QUESTION_ASKED"
    assert (by_id[second]["current_question"], by_id[second]["num_questions"]) == (1, 1)
    assert by_id[third]["role"] == "Backend" and by_id[third]["language"] == "es"


def test_historial_solo_incluye_sesiones_del_usuario(client, repo):
    mine = start(repo)
    start(repo, user=OTHER)
    ids = [s["session_id"] for s in client.get("/sessions").json()["sessions"]]
    assert ids == [mine]


def test_historial_no_expone_datos_internos(client, repo):
    sid = start(repo)
    play(repo, sid, 1)
    response = client.get("/sessions")
    assert_no_leaks(response)


def test_historial_respeta_el_limite(client, repo, clock):
    for _ in range(3):
        start(repo)
        clock.tick()
    assert len(client.get("/sessions?limit=2").json()["sessions"]) == 2


@pytest.mark.parametrize("limit", [0, -1, 101, "abc"])
def test_limite_invalido_da_422(client, limit):
    assert client.get(f"/sessions?limit={limit}").status_code == 422


def test_historial_sin_identidad_da_403(repo):
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    try:
        response = TestClient(app).get("/sessions")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


def test_historial_con_identidad_del_evento(repo):
    start(repo, user="us-east-2:duena")
    start(repo, user="us-east-2:otra")
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    event = api_gateway_event(
        "GET", "/sessions", identity={"cognitoIdentityId": "us-east-2:duena", "sourceIp": "1.1.1.1"}
    )
    try:
        result = handler(event, None)
    finally:
        app.dependency_overrides.clear()
    assert result["statusCode"] == 200
    assert len(json.loads(result["body"])["sessions"]) == 1


# ---------- GET /sessions/{id} ----------


def test_detalle_de_una_sesion_en_curso(client, repo):
    sid = start(repo)
    play(repo, sid, 1)

    response = client.get(f"/sessions/{sid}")

    assert response.status_code == 200
    body = response.json()
    assert set(body) == SUMMARY_KEYS | {"turns", "evaluation"}
    assert body["session_id"] == sid
    assert (body["status"], body["current_question"], body["num_questions"]) == (
        "QUESTION_ASKED", 2, 5,
    )
    assert body["evaluation"] is None
    assert [(t["question_index"], t["type"], t["text"]) for t in body["turns"]] == [
        (1, "QUESTION", "Pregunta 1"),
        (1, "ANSWER", "Respuesta 1"),
        (1, "FOLLOW_UP", "Repregunta 1"),
        (1, "FOLLOWUP_ANSWER", "Respuesta final 1"),
        (2, "QUESTION", "Pregunta 2"),
    ]
    assert all(set(t) == {"question_index", "type", "text", "created_at"} for t in body["turns"])
    assert_no_leaks(response)


def test_detalle_de_una_sesion_completada_incluye_la_evaluacion(client, repo):
    sid = start(repo, num_questions=1)
    play(repo, sid, 1, last=True)

    response = client.get(f"/sessions/{sid}")

    body = response.json()
    assert body["status"] == "COMPLETED"
    assert body["evaluation"]["puntaje_global"] == 8.0
    assert body["evaluation"]["claridad"] == {"score": 8, "feedback": "Bien."}
    assert body["evaluation"]["resumen"] == "ok"
    assert len(body["turns"]) == 4
    assert_no_leaks(response)


def test_detalle_de_una_sesion_ajena_o_inexistente_da_404(client, repo):
    theirs = start(repo, user=OTHER)
    assert client.get(f"/sessions/{theirs}").status_code == 404
    assert client.get(f"/sessions/{'0' * 32}").status_code == 404


@pytest.mark.parametrize("bad_id", ["abc", "A" * 32, "g" * 32, "0" * 31])
def test_detalle_con_id_invalido_da_422(client, bad_id):
    assert client.get(f"/sessions/{bad_id}").status_code == 422


def test_detalle_sin_identidad_da_403(repo):
    sid = start(repo)
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)
    try:
        response = TestClient(app).get(f"/sessions/{sid}")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 403


def test_detalle_con_identidad_del_evento_solo_para_el_dueno(repo):
    sid = start(repo, user="us-east-2:duena")
    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)

    def get(identity):
        event = api_gateway_event("GET", f"/sessions/{sid}", identity=identity)
        return handler(event, None)["statusCode"]

    try:
        assert get({"cognitoIdentityId": "us-east-2:duena"}) == 200
        assert get({"cognitoIdentityId": "us-east-2:intruso"}) == 404
        assert get({}) == 403
    finally:
        app.dependency_overrides.clear()
