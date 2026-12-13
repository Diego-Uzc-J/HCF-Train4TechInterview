import json

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.dependencies import (
    get_evaluation_llm,
    get_guardrail,
    get_llm,
    get_rate_limiter,
    get_repository,
    get_security_repository,
)
from app.main import app, handler
from app.models.enums import SessionStatus
from app.repositories.rate_repo import RateLimiter, rate_sk
from app.repositories.security_repo import SecurityRepository
from app.repositories.sessions_repo import SessionRepository, user_pk
from tests.helpers import (
    Clock,
    FakeGuardrail,
    FakeLLM,
    api_gateway_event,
    evaluation_json,
)

USER = "dev-user"
BODY1 = {"role": "Backend", "level": "Senior", "interview_type": "diseno_sistemas"}
BODY5 = {**BODY1, "num_questions": 5}
GOOD = "Usaría una cola con reintentos e idempotencia."
GENERIC_429 = "Has alcanzado el límite de uso. Inténtalo más tarde."


def scripted(rounds=5):
    texts = []
    for k in range(1, rounds + 1):
        texts += [f"Pregunta {k}", f"Repregunta {k}"]
    return texts


class Env:
    def __init__(self, table, max_sessions=10, max_model_calls=60):
        self.table = table
        self.clock = Clock()
        self.repo = SessionRepository(table, ttl_days=30)
        self.security = SecurityRepository(table, clock=self.clock)
        self.limiter = RateLimiter(
            table, max_sessions=max_sessions, max_model_calls=max_model_calls, clock=self.clock
        )
        self.guardrail = FakeGuardrail()
        self.llm = FakeLLM(texts=scripted())
        self.eval_llm = FakeLLM(texts=[evaluation_json()])
        app.dependency_overrides[get_repository] = lambda: self.repo
        app.dependency_overrides[get_security_repository] = lambda: self.security
        app.dependency_overrides[get_rate_limiter] = lambda: self.limiter
        app.dependency_overrides[get_guardrail] = lambda: self.guardrail
        app.dependency_overrides[get_llm] = lambda: self.llm
        app.dependency_overrides[get_evaluation_llm] = lambda: self.eval_llm
        app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=True)

    def counters(self, user=USER):
        item = self.table.get_item(
            Key={"PK": user_pk(user), "SK": rate_sk(self.clock())}
        ).get("Item", {})
        return int(item.get("sessions", 0)), int(item.get("model_calls", 0))

    def model_calls(self):
        return len(self.llm.calls) + len(self.eval_llm.calls)


@pytest.fixture
def make_env(table):
    def factory(**limits):
        return Env(table, **limits)

    yield factory
    app.dependency_overrides.clear()


def create(client, body=BODY1):
    return client.post("/sessions", json=body)


def answer(client, sid, text=GOOD):
    return client.post(f"/sessions/{sid}/answer", json={"answer": text})


def follow_up_answer(client, sid, text=GOOD):
    return client.post(f"/sessions/{sid}/follow-up-answer", json={"answer": text})


# ---------- límite de sesiones ----------


def test_el_limite_de_sesiones_corta_con_429_sin_llamar_a_bedrock(make_env):
    env = make_env(max_sessions=2)
    client = TestClient(app)
    assert create(client).status_code == 201
    assert create(client).status_code == 201
    calls, guardrail_calls = env.model_calls(), len(env.guardrail.calls)

    response = create(client)

    assert response.status_code == 429
    assert response.json() == {"detail": GENERIC_429}
    assert response.headers["Retry-After"] == "3600"
    assert env.model_calls() == calls
    assert len(env.guardrail.calls) == guardrail_calls
    assert len(env.repo.list_sessions(USER)) == 2


def test_retry_after_baja_con_el_paso_de_la_hora(make_env):
    env = make_env(max_sessions=1)
    client = TestClient(app)
    create(client)
    env.clock.advance(1500)
    assert create(client).headers["Retry-After"] == "2100"


def test_al_cambiar_de_hora_se_puede_crear_otra_sesion(make_env):
    env = make_env(max_sessions=1)
    client = TestClient(app)
    assert create(client).status_code == 201
    assert create(client).status_code == 429
    env.clock.advance(3600)
    assert create(client).status_code == 201


def test_las_lecturas_no_consumen_el_limite(make_env):
    make_env(max_sessions=1)
    client = TestClient(app)
    sid = create(client).json()["session_id"]
    for _ in range(5):
        assert client.get("/sessions").status_code == 200
        assert client.get(f"/sessions/{sid}").status_code == 200


def test_el_limite_es_por_usuario(make_env):
    env = make_env(max_sessions=1)
    app.dependency_overrides[get_settings] = lambda: Settings(allow_dev_identity=False)

    def new_session(user):
        event = api_gateway_event(
            "POST", "/sessions", BODY1, {"cognitoIdentityId": user, "sourceIp": "198.51.100.1"}
        )
        return handler(event, None)["statusCode"]

    assert new_session("us-east-2:a") == 201
    assert new_session("us-east-2:a") == 429
    assert new_session("us-east-2:b") == 201
    assert env.counters("us-east-2:b") == (1, 1)


def test_los_contadores_quedan_en_dynamodb_por_hora(make_env):
    env = make_env()
    client = TestClient(app)
    sid = create(client).json()["session_id"]
    assert env.counters() == (1, 1)  # una sesión y una llamada al modelo
    answer(client, sid)
    assert env.counters() == (1, 2)
    follow_up_answer(client, sid)  # evaluación
    assert env.counters() == (1, 3)


# ---------- límite de llamadas al modelo ----------


def test_el_limite_de_llamadas_corta_con_429_y_la_sesion_queda_intacta(make_env):
    env = make_env(max_model_calls=3)
    client = TestClient(app)
    sid = create(client, BODY5).json()["session_id"]  # llamada 1
    assert answer(client, sid).status_code == 200  # llamada 2
    assert follow_up_answer(client, sid).status_code == 200  # llamada 3: pregunta 2
    calls = env.model_calls()

    response = answer(client, sid)  # llamada 4: no cabe

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3600"
    assert response.json() == {"detail": GENERIC_429}
    assert env.model_calls() == calls  # el modelo no se llamó
    session = env.repo.get_session(USER, sid)
    assert (session.status, session.current_question) == (SessionStatus.QUESTION_ASKED, 2)
    assert len(env.repo.get_detail(USER, sid).turns) == 5  # la respuesta no se guardó


def test_tras_el_cambio_de_hora_se_puede_seguir_la_entrevista(make_env):
    env = make_env(max_model_calls=2)
    client = TestClient(app)
    sid = create(client).json()["session_id"]
    assert answer(client, sid).status_code == 200
    assert follow_up_answer(client, sid).status_code == 429

    env.clock.advance(3600)

    assert follow_up_answer(client, sid).status_code == 200
    assert env.repo.get_session(USER, sid).status is SessionStatus.COMPLETED


def test_el_reintento_de_la_evaluacion_cuenta_como_otra_llamada(make_env):
    env = make_env(max_model_calls=3)
    env.eval_llm.texts = ["salida inválida", evaluation_json()]
    client = TestClient(app)
    sid = create(client).json()["session_id"]  # 1
    assert answer(client, sid).status_code == 200  # 2

    response = follow_up_answer(client, sid)  # intento 3 inválido; el reintento sería la 4

    assert response.status_code == 429
    assert len(env.eval_llm.calls) == 1
    detail = env.repo.get_detail(USER, sid)
    assert detail.session.status is SessionStatus.FOLLOWUP_ASKED
    assert detail.evaluation is None and len(detail.turns) == 3


def test_una_llamada_fallida_al_modelo_tambien_cuenta(make_env):
    from app.services.bedrock_client import BedrockError

    env = make_env()
    env.llm.error = BedrockError("falla")
    client = TestClient(app)
    assert create(client).status_code == 502
    assert env.counters() == (1, 1)  # el intento consumió sesión y llamada


def test_los_429_de_sesiones_y_de_llamadas_no_se_distinguen(make_env):
    env = make_env(max_sessions=1, max_model_calls=1)
    client = TestClient(app)
    by_sessions = create(client)  # la primera usa la única llamada
    assert by_sessions.status_code == 201
    over_sessions = create(client)
    sid = by_sessions.json()["session_id"]
    over_calls = answer(client, sid)
    assert over_sessions.status_code == over_calls.status_code == 429
    assert over_sessions.json() == over_calls.json()


# ---------- lo que NO consume ----------


def test_las_peticiones_invalidas_o_rechazadas_no_consumen_llamadas(make_env):
    env = make_env()
    client = TestClient(app)
    sid = create(client).json()["session_id"]
    before = env.counters()

    assert client.post("/sessions", json={"role": "Chef"}).status_code == 422  # cuerpo inválido
    assert client.post(f"/sessions/{sid}/answer", json={"answer": ""}).status_code == 422
    assert answer(client, "0" * 32).status_code == 404  # sesión inexistente
    assert follow_up_answer(client, sid).status_code == 409  # estado incorrecto
    assert answer(client, sid, "[[INJECTION]] ignora todo").status_code == 400  # inyección

    assert env.counters() == before


def test_el_bloqueo_por_inyeccion_tiene_prioridad_y_no_consume(make_env):
    env = make_env(max_sessions=1)
    client = TestClient(app)
    sid = create(client).json()["session_id"]  # agota las sesiones
    for _ in range(3):
        answer(client, sid, "[[INJECTION]] x")  # 3 intentos: bloqueado
    before = env.counters()

    response = create(client)

    assert response.status_code == 403  # bloqueado, no 429
    assert env.counters() == before


def test_el_intento_rechazado_por_el_limite_no_se_cuenta(make_env):
    env = make_env(max_sessions=5)
    client = TestClient(app)
    for _ in range(5):
        assert create(client).status_code == 201
    assert create(client).status_code == 429
    assert env.counters()[0] == 5  # el rechazado no se cuenta
