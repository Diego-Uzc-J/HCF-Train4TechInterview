from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.models.domain import Evaluation, SessionConfig, Turn
from app.models.enums import SessionStatus, TurnType
from app.repositories.errors import InvalidTransition, SessionNotFound
from app.repositories.sessions_repo import SessionRepository, user_pk

USER = "us-east-2:user-a"
OTHER = "us-east-2:user-b"
T0 = datetime(2026, 1, 15, 12, 0, tzinfo=UTC)
CONFIG = SessionConfig(role="Backend", level="Senior", interview_type="diseno_sistemas")


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def tick(self, minutes=1):
        self.now += timedelta(minutes=minutes)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(table, clock):
    ids = iter(f"s{i}" for i in range(1000))
    return SessionRepository(table, ttl_days=30, clock=clock, id_factory=lambda: next(ids))


def question():
    return Turn(
        type=TurnType.QUESTION,
        text="¿Cómo diseñarías un acortador de URLs?",
        prompt="system+user prompt",
        model_id="us.amazon.nova-lite-v1:0",
        input_tokens=120,
        output_tokens=40,
        latency_ms=850,
        guardrail_result={"action": "NONE"},
    )


def answer():
    return Turn(type=TurnType.ANSWER, text="Usaría una base clave-valor.")


def follow_up():
    return Turn(type=TurnType.FOLLOW_UP, text="¿Cómo evitas colisiones?")


def final_answer():
    return Turn(type=TurnType.FINAL_ANSWER, text="Con un contador distribuido.")


def evaluation():
    c = {"score": 8, "feedback": "Bien."}
    return Evaluation(
        claridad=c, complejidad=c, casos_borde={"score": 6, "feedback": "Faltan."},
        comunicacion=c, resumen="Buen trabajo.",
    )


def new_session(repo, user=USER):
    return repo.create_session(
        user, CONFIG, question(), source_ip="203.0.113.7", user_agent="pytest"
    )


def test_crear_sesion_guarda_meta_y_primer_turno(repo, table):
    session = new_session(repo)

    assert session.status is SessionStatus.QUESTION_ASKED
    meta = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{session.session_id}#META"})["Item"]
    assert meta["source_ip"] == "203.0.113.7"
    assert meta["user_agent"] == "pytest"
    assert meta["role"] == "Backend"
    assert meta["status"] == "QUESTION_ASKED"
    turn = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{session.session_id}#TURN#01"})["Item"]
    assert turn["model_id"] == "us.amazon.nova-lite-v1:0"
    assert turn["input_tokens"] == 120
    assert turn["guardrail_result"] == {"action": "NONE"}


def test_ttl_de_30_dias_en_meta_turnos_y_evaluacion(repo, table):
    session = new_session(repo)
    repo.record_followup(USER, session.session_id, answer(), follow_up())
    repo.complete_session(USER, session.session_id, final_answer(), evaluation())

    expected = int(T0.timestamp()) + 30 * 86400
    items = table.query(
        KeyConditionExpression="PK = :pk", ExpressionAttributeValues={":pk": user_pk(USER)}
    )["Items"]
    assert len(items) == 1 + 4 + 1  # META + 4 turnos + EVAL
    assert {int(i["ttl"]) for i in items} == {expected}


def test_ttl_es_configurable(table, clock):
    repo = SessionRepository(table, ttl_days=7, clock=clock)
    session = new_session(repo)
    meta = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{session.session_id}#META"})["Item"]
    assert int(meta["ttl"]) == int(T0.timestamp()) + 7 * 86400


def test_crear_sesion_exige_turno_question(repo):
    with pytest.raises(ValueError):
        repo.create_session(USER, CONFIG, answer())


def test_flujo_completo_avanza_estados_y_guarda_evaluacion(repo, clock):
    session = new_session(repo)
    sid = session.session_id

    clock.tick()
    s = repo.record_followup(USER, sid, answer(), follow_up())
    assert s.status is SessionStatus.FOLLOWUP_ASKED
    assert s.updated_at > s.created_at

    s = repo.complete_session(USER, sid, final_answer(), evaluation())
    assert s.status is SessionStatus.COMPLETED

    detail = repo.get_detail(USER, sid)
    assert [t.type for t in detail.turns] == [
        TurnType.QUESTION, TurnType.ANSWER, TurnType.FOLLOW_UP, TurnType.FINAL_ANSWER,
    ]
    assert all(t.created_at for t in detail.turns)
    assert detail.evaluation.puntaje_global == 7.5
    assert detail.evaluation.casos_borde.score == 6


def test_detalle_sin_evaluacion_mientras_no_se_completa(repo):
    session = new_session(repo)
    detail = repo.get_detail(USER, session.session_id)
    assert detail.evaluation is None
    assert len(detail.turns) == 1


def test_transicion_invalida_desde_question_asked(repo, table):
    session = new_session(repo)
    with pytest.raises(InvalidTransition) as exc:
        repo.complete_session(USER, session.session_id, final_answer(), evaluation())
    assert exc.value.expected == "FOLLOWUP_ASKED"
    assert exc.value.actual == "QUESTION_ASKED"

    # No quedó nada escrito: solo META y la pregunta.
    detail = repo.get_detail(USER, session.session_id)
    assert len(detail.turns) == 1
    assert detail.evaluation is None
    assert detail.session.status is SessionStatus.QUESTION_ASKED


def test_no_se_puede_repetir_una_transicion(repo):
    session = new_session(repo)
    repo.record_followup(USER, session.session_id, answer(), follow_up())
    with pytest.raises(InvalidTransition):
        repo.record_followup(USER, session.session_id, answer(), follow_up())


def test_sesion_completada_no_acepta_mas_transiciones(repo):
    session = new_session(repo)
    repo.record_followup(USER, session.session_id, answer(), follow_up())
    repo.complete_session(USER, session.session_id, final_answer(), evaluation())
    with pytest.raises(InvalidTransition):
        repo.complete_session(USER, session.session_id, final_answer(), evaluation())


def test_sesion_inexistente(repo):
    with pytest.raises(SessionNotFound):
        repo.record_followup(USER, "no-existe", answer(), follow_up())
    assert repo.get_session(USER, "no-existe") is None
    assert repo.get_detail(USER, "no-existe") is None


def test_sesion_de_otro_usuario_se_trata_como_inexistente(repo):
    session = new_session(repo, user=USER)
    assert repo.get_session(OTHER, session.session_id) is None
    assert repo.get_detail(OTHER, session.session_id) is None
    with pytest.raises(SessionNotFound):
        repo.record_followup(OTHER, session.session_id, answer(), follow_up())
    # La sesión del dueño sigue intacta.
    assert repo.get_session(USER, session.session_id).status is SessionStatus.QUESTION_ASKED


def test_tipo_de_turno_incorrecto_se_rechaza(repo):
    session = new_session(repo)
    with pytest.raises(ValueError):
        repo.record_followup(USER, session.session_id, follow_up(), follow_up())


def test_concurrencia_solo_una_peticion_avanza_la_sesion(repo):
    session = new_session(repo)

    def attempt(_):
        try:
            repo.record_followup(USER, session.session_id, answer(), follow_up())
            return "ok"
        except InvalidTransition:
            return "conflicto"

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))

    assert results.count("ok") == 1
    assert results.count("conflicto") == 5
    detail = repo.get_detail(USER, session.session_id)
    assert [t.type for t in detail.turns] == [
        TurnType.QUESTION, TurnType.ANSWER, TurnType.FOLLOW_UP,
    ]


def test_historial_ordenado_de_mas_reciente_a_mas_antigua(repo, clock):
    first = new_session(repo)
    clock.tick()
    second = new_session(repo)
    clock.tick()
    third = new_session(repo)

    sessions = repo.list_sessions(USER)
    assert [s.session_id for s in sessions] == [
        third.session_id, second.session_id, first.session_id,
    ]


def test_historial_solo_incluye_sesiones_del_usuario_y_no_turnos(repo):
    mine = new_session(repo, user=USER)
    repo.record_followup(USER, mine.session_id, answer(), follow_up())
    new_session(repo, user=OTHER)

    sessions = repo.list_sessions(USER)
    assert [s.session_id for s in sessions] == [mine.session_id]
    assert sessions[0].status is SessionStatus.FOLLOWUP_ASKED


def test_historial_respeta_el_limite(repo, clock):
    for _ in range(3):
        new_session(repo)
        clock.tick()
    assert len(repo.list_sessions(USER, limit=2)) == 2
