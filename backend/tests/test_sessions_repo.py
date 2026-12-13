import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.models.domain import Evaluation, EvaluationMetadata, SessionConfig, Turn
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


def serialize_writes(repo):
    """Serializa las transacciones de moto para las pruebas con hilos.

    Al cancelar una transacción, moto restaura una copia de toda la tabla y no
    protege el acceso entre hilos, así que una transacción perdedora puede borrar
    lo que escribió la ganadora. DynamoDB real aísla las transacciones. Con el
    bloqueo se sigue probando lo importante: la condición se evalúa en el momento
    de escribir y solo una de las peticiones la cumple.
    """
    lock = threading.Lock()
    original = repo._client.transact_write_items

    def locked(**kwargs):
        with lock:
            return original(**kwargs)

    repo._client.transact_write_items = locked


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
    return Turn(type=TurnType.FOLLOWUP_ANSWER, text="Con un contador distribuido.")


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
    repo.record_followup(USER, session.session_id, answer(), follow_up(), question_index=1)
    repo.complete_session(USER, session.session_id, final_answer(), evaluation(), question_index=1)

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
    s = repo.record_followup(USER, sid, answer(), follow_up(), question_index=1)
    assert s.status is SessionStatus.FOLLOWUP_ASKED
    assert s.updated_at > s.created_at

    s = repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=1)
    assert s.status is SessionStatus.COMPLETED

    detail = repo.get_detail(USER, sid)
    assert [t.type for t in detail.turns] == [
        TurnType.QUESTION, TurnType.ANSWER, TurnType.FOLLOW_UP, TurnType.FOLLOWUP_ANSWER,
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
        repo.complete_session(USER, session.session_id, final_answer(), evaluation(), question_index=1)
    assert exc.value.expected == "FOLLOWUP_ASKED"
    assert exc.value.actual == "QUESTION_ASKED"

    # No quedó nada escrito: solo META y la pregunta.
    detail = repo.get_detail(USER, session.session_id)
    assert len(detail.turns) == 1
    assert detail.evaluation is None
    assert detail.session.status is SessionStatus.QUESTION_ASKED


def test_no_se_puede_repetir_una_transicion(repo):
    session = new_session(repo)
    repo.record_followup(USER, session.session_id, answer(), follow_up(), question_index=1)
    with pytest.raises(InvalidTransition):
        repo.record_followup(USER, session.session_id, answer(), follow_up(), question_index=1)


def test_sesion_completada_no_acepta_mas_transiciones(repo):
    session = new_session(repo)
    repo.record_followup(USER, session.session_id, answer(), follow_up(), question_index=1)
    repo.complete_session(USER, session.session_id, final_answer(), evaluation(), question_index=1)
    with pytest.raises(InvalidTransition):
        repo.complete_session(USER, session.session_id, final_answer(), evaluation(), question_index=1)


def test_sesion_inexistente(repo):
    with pytest.raises(SessionNotFound):
        repo.record_followup(USER, "no-existe", answer(), follow_up(), question_index=1)
    assert repo.get_session(USER, "no-existe") is None
    assert repo.get_detail(USER, "no-existe") is None


def test_sesion_de_otro_usuario_se_trata_como_inexistente(repo):
    session = new_session(repo, user=USER)
    assert repo.get_session(OTHER, session.session_id) is None
    assert repo.get_detail(OTHER, session.session_id) is None
    with pytest.raises(SessionNotFound):
        repo.record_followup(OTHER, session.session_id, answer(), follow_up(), question_index=1)
    # La sesión del dueño sigue intacta.
    assert repo.get_session(USER, session.session_id).status is SessionStatus.QUESTION_ASKED


def test_tipo_de_turno_incorrecto_se_rechaza(repo):
    session = new_session(repo)
    with pytest.raises(ValueError):
        repo.record_followup(USER, session.session_id, follow_up(), follow_up(), question_index=1)


def test_concurrencia_solo_una_peticion_avanza_la_sesion(repo):
    serialize_writes(repo)
    session = new_session(repo)

    def attempt(_):
        try:
            repo.record_followup(USER, session.session_id, answer(), follow_up(), question_index=1)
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
    repo.record_followup(USER, mine.session_id, answer(), follow_up(), question_index=1)
    new_session(repo, user=OTHER)

    sessions = repo.list_sessions(USER)
    assert [s.session_id for s in sessions] == [mine.session_id]
    assert sessions[0].status is SessionStatus.FOLLOWUP_ASKED


def test_historial_respeta_el_limite(repo, clock):
    for _ in range(3):
        new_session(repo)
        clock.tick()
    assert len(repo.list_sessions(USER, limit=2)) == 2


# ---------- entrevistas de 5 preguntas (Task 4.1) ----------

CONFIG5 = SessionConfig(
    role="Backend", level="Senior", interview_type="diseno_sistemas", num_questions=5
)


def question_turn(n):
    return Turn(type=TurnType.QUESTION, text=f"Pregunta número {n}")


def new_session5(repo, user=USER):
    return repo.create_session(user, CONFIG5, question_turn(1), source_ip="203.0.113.7")


def play_followup(repo, sid, k, user=USER):
    """Respuesta y repregunta de la ronda k."""
    return repo.record_followup(user, sid, answer(), follow_up(), question_index=k)


def play_next(repo, sid, k, user=USER):
    """Respuesta a la repregunta de la ronda k y pregunta k + 1."""
    return repo.advance_to_next_question(
        user, sid, final_answer(), question_turn(k + 1), question_index=k
    )


def play_rounds(repo, sid, upto):
    """Juega las rondas 1..upto dejando la sesión en QUESTION_ASKED de la ronda upto + 1."""
    for k in range(1, upto + 1):
        play_followup(repo, sid, k)
        play_next(repo, sid, k)


def test_la_sesion_guarda_num_questions_y_empieza_en_la_ronda_1(repo, table):
    session = new_session5(repo)
    assert (session.num_questions, session.current_question) == (5, 1)
    meta = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{session.session_id}#META"})["Item"]
    assert meta["num_questions"] == 5
    assert meta["current_question"] == 1


def test_la_sesion_de_1_pregunta_conserva_el_valor_por_defecto(repo):
    session = new_session(repo)
    assert (session.num_questions, session.current_question) == (1, 1)


def test_entrevista_de_5_rondas_completa(repo):
    sid = new_session5(repo).session_id

    for k in range(1, 5):
        s = play_followup(repo, sid, k)
        assert (s.status, s.current_question) == (SessionStatus.FOLLOWUP_ASKED, k)
        s = play_next(repo, sid, k)
        assert (s.status, s.current_question) == (SessionStatus.QUESTION_ASKED, k + 1)

    play_followup(repo, sid, 5)
    s = repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=5)
    assert s.status is SessionStatus.COMPLETED
    assert s.current_question == 5

    detail = repo.get_detail(USER, sid)
    assert len(detail.turns) == 20
    expected_types = [
        TurnType.QUESTION, TurnType.ANSWER, TurnType.FOLLOW_UP, TurnType.FOLLOWUP_ANSWER,
    ] * 5
    assert [t.type for t in detail.turns] == expected_types
    assert [t.question_index for t in detail.turns] == [k for k in range(1, 6) for _ in range(4)]
    assert detail.evaluation.puntaje_global == 7.5


def test_numeracion_de_turnos_por_ronda_en_las_claves(repo, table):
    sid = new_session5(repo).session_id
    play_rounds(repo, sid, 2)

    keys = sorted(
        i["SK"].split("#TURN#")[1]
        for i in table.query(
            KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
            ExpressionAttributeValues={":pk": user_pk(USER), ":p": f"SESSION#{sid}#TURN#"},
        )["Items"]
    )
    # Ronda 1: 01-04. Ronda 2: 05-08 (la 09 es la pregunta 3).
    assert keys == ["01", "02", "03", "04", "05", "06", "07", "08", "09"]


def test_los_turnos_guardan_el_question_index_de_su_ronda(repo):
    sid = new_session5(repo).session_id
    play_followup(repo, sid, 1)
    play_next(repo, sid, 1)

    turns = repo.get_detail(USER, sid).turns
    # La respuesta a la repregunta pertenece a la ronda 1. La pregunta nueva, a la 2.
    assert [(t.type, t.question_index) for t in turns] == [
        (TurnType.QUESTION, 1),
        (TurnType.ANSWER, 1),
        (TurnType.FOLLOW_UP, 1),
        (TurnType.FOLLOWUP_ANSWER, 1),
        (TurnType.QUESTION, 2),
    ]


def test_avanzar_de_ronda_en_la_ultima_es_invalido(repo):
    sid = new_session5(repo).session_id
    play_rounds(repo, sid, 4)
    play_followup(repo, sid, 5)

    with pytest.raises(InvalidTransition) as exc:
        play_next(repo, sid, 5)
    assert (exc.value.expected, exc.value.actual) == ("ronda intermedia", "última ronda")
    assert repo.get_session(USER, sid).status is SessionStatus.FOLLOWUP_ASKED
    assert len(repo.get_detail(USER, sid).turns) == 19  # no se escribió nada


def test_completar_en_una_ronda_intermedia_es_invalido(repo):
    sid = new_session5(repo).session_id
    play_followup(repo, sid, 1)

    with pytest.raises(InvalidTransition) as exc:
        repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=1)
    assert (exc.value.expected, exc.value.actual) == ("última ronda", "ronda intermedia")
    detail = repo.get_detail(USER, sid)
    assert detail.session.status is SessionStatus.FOLLOWUP_ASKED
    assert detail.evaluation is None
    assert len(detail.turns) == 3


def test_una_ronda_que_no_es_la_actual_es_invalida(repo):
    sid = new_session5(repo).session_id
    play_rounds(repo, sid, 1)  # ahora está en QUESTION_ASKED de la ronda 2

    with pytest.raises(InvalidTransition) as exc:
        play_followup(repo, sid, 1)
    assert "ronda 1" in exc.value.expected and "ronda 2" in exc.value.actual
    with pytest.raises(InvalidTransition):
        play_followup(repo, sid, 3)
    assert len(repo.get_detail(USER, sid).turns) == 5


def test_no_se_puede_repetir_el_avance_de_ronda(repo):
    sid = new_session5(repo).session_id
    play_followup(repo, sid, 1)
    play_next(repo, sid, 1)
    with pytest.raises(InvalidTransition):
        play_next(repo, sid, 1)
    assert repo.get_session(USER, sid).current_question == 2


def test_followup_antes_de_responder_la_pregunta_es_invalido(repo):
    sid = new_session5(repo).session_id
    with pytest.raises(InvalidTransition):
        play_next(repo, sid, 1)  # sigue en QUESTION_ASKED


def test_concurrencia_al_avanzar_de_ronda_solo_una_peticion_gana(repo):
    serialize_writes(repo)
    sid = new_session5(repo).session_id
    play_followup(repo, sid, 1)

    def attempt(_):
        try:
            play_next(repo, sid, 1)
            return "ok"
        except InvalidTransition:
            return "conflicto"

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(attempt, range(6)))

    assert results.count("ok") == 1
    assert results.count("conflicto") == 5
    assert repo.get_session(USER, sid).current_question == 2
    assert len(repo.get_detail(USER, sid).turns) == 5


def test_el_historial_muestra_el_progreso(repo, clock):
    sid = new_session5(repo).session_id
    play_rounds(repo, sid, 2)
    clock.tick()
    other = new_session(repo)

    sessions = repo.list_sessions(USER)
    assert [s.session_id for s in sessions] == [other.session_id, sid]
    progress = {s.session_id: (s.current_question, s.num_questions) for s in sessions}
    assert progress == {sid: (3, 5), other.session_id: (1, 1)}


@pytest.mark.parametrize("index", [0, 6, -1])
def test_question_index_fuera_de_rango_se_rechaza(repo, index):
    sid = new_session5(repo).session_id
    with pytest.raises(ValueError):
        play_followup(repo, sid, index)


def test_tipo_de_turno_incorrecto_en_el_avance_de_ronda(repo):
    sid = new_session5(repo).session_id
    play_followup(repo, sid, 1)
    with pytest.raises(ValueError):
        repo.advance_to_next_question(USER, sid, answer(), question_turn(2), question_index=1)
    with pytest.raises(ValueError):
        repo.advance_to_next_question(USER, sid, final_answer(), follow_up(), question_index=1)


def test_la_sesion_de_otro_usuario_no_avanza_de_ronda(repo):
    sid = new_session5(repo, user=USER).session_id
    play_followup(repo, sid, 1)
    with pytest.raises(SessionNotFound):
        play_next(repo, sid, 1, user=OTHER)
    assert repo.get_session(USER, sid).current_question == 1


def test_ttl_en_los_20_turnos_y_la_evaluacion(repo, table):
    sid = new_session5(repo).session_id
    play_rounds(repo, sid, 4)
    play_followup(repo, sid, 5)
    repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=5)

    items = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": user_pk(USER), ":p": f"SESSION#{sid}#"},
    )["Items"]
    assert len(items) == 1 + 20 + 1  # META + 20 turnos + EVAL
    assert all("ttl" in i for i in items)


def test_complete_session_guarda_los_metadatos_de_la_evaluacion(repo, table):
    sid = new_session(repo).session_id
    repo.record_followup(USER, sid, answer(), follow_up(), question_index=1)
    metadata = EvaluationMetadata(
        model_id="us.amazon.nova-lite-v1:0", prompt_version="evaluation-v1",
        input_tokens=900, output_tokens=300, latency_ms=4200, attempts=2,
    )

    repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=1, metadata=metadata)

    item = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{sid}#EVAL"})["Item"]
    assert item["model_id"] == "us.amazon.nova-lite-v1:0"
    assert item["prompt_version"] == "evaluation-v1"
    assert (item["input_tokens"], item["output_tokens"], item["latency_ms"]) == (900, 300, 4200)
    assert item["attempts"] == 2
    # La evaluación sigue leyéndose igual con los metadatos presentes.
    assert repo.get_detail(USER, sid).evaluation.puntaje_global == 7.5


def test_complete_session_sin_metadatos_sigue_funcionando(repo, table):
    sid = new_session(repo).session_id
    repo.record_followup(USER, sid, answer(), follow_up(), question_index=1)
    repo.complete_session(USER, sid, final_answer(), evaluation(), question_index=1)
    item = table.get_item(Key={"PK": user_pk(USER), "SK": f"SESSION#{sid}#EVAL"})["Item"]
    assert "model_id" not in item
