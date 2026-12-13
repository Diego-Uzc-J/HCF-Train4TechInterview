import pytest
from pydantic import ValidationError

from app.models.domain import Evaluation, SessionConfig, Turn
from app.models.enums import TurnType


def criterion(score=7, feedback="Bien."):
    return {"score": score, "feedback": feedback}


def evaluation_data(**overrides):
    data = {
        "claridad": criterion(8),
        "complejidad": criterion(7),
        "casos_borde": criterion(6),
        "comunicacion": criterion(9),
        "resumen": "Buen desempeño general.",
    }
    data.update(overrides)
    return data


def test_config_valida_y_aplica_idioma_por_defecto():
    config = SessionConfig(role="Backend", level="Senior", interview_type="coding")
    assert config.language.value == "es"


@pytest.mark.parametrize(
    "field,value",
    [
        ("role", "Chef"),
        ("level", "Principal"),
        ("interview_type", "oral"),
        ("language", "fr"),
    ],
)
def test_config_rechaza_valores_fuera_de_la_lista(field, value):
    data = {"role": "Backend", "level": "Junior", "interview_type": "coding", field: value}
    with pytest.raises(ValidationError):
        SessionConfig(**data)


def test_config_rechaza_campos_extra():
    with pytest.raises(ValidationError):
        SessionConfig(role="Cloud", level="Junior", interview_type="coding", admin=True)


def test_puntaje_global_es_el_promedio_con_un_decimal():
    evaluation = Evaluation(**evaluation_data())
    assert evaluation.puntaje_global == 7.5
    assert evaluation.model_dump()["puntaje_global"] == 7.5


def test_puntaje_global_enviado_por_el_modelo_se_ignora():
    evaluation = Evaluation(**evaluation_data(puntaje_global=10))
    assert evaluation.puntaje_global == 7.5


@pytest.mark.parametrize("score", [0, 11, -1, 7.5])
def test_score_fuera_de_rango_o_no_entero_es_invalido(score):
    with pytest.raises(ValidationError):
        Evaluation(**evaluation_data(claridad=criterion(score)))


def test_feedback_vacio_es_invalido():
    with pytest.raises(ValidationError):
        Evaluation(**evaluation_data(claridad=criterion(5, "   ")))


def test_turno_con_texto_vacio_es_invalido():
    with pytest.raises(ValidationError):
        Turn(type=TurnType.QUESTION, text="  ")


# ---------- num_questions, rondas y numeración de turnos (Task 4.1) ----------

from app.models.domain import Session  # noqa: E402
from app.models.enums import turn_number  # noqa: E402


@pytest.mark.parametrize("value", [1, 5])
def test_num_questions_acepta_1_y_5(value):
    config = SessionConfig(
        role="Cloud", level="Junior", interview_type="coding", num_questions=value
    )
    assert config.num_questions == value


@pytest.mark.parametrize("value", [0, 2, 3, 4, 6, -1, "5", 5.0, True, False, None])
def test_num_questions_rechaza_otros_valores(value):
    with pytest.raises(ValidationError):
        SessionConfig(role="Cloud", level="Junior", interview_type="coding", num_questions=value)


def test_num_questions_por_defecto_es_1():
    config = SessionConfig(role="Cloud", level="Junior", interview_type="coding")
    assert config.num_questions == 1


def test_la_sesion_empieza_en_la_ronda_1():
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    session = Session(
        session_id="s", user_id="u", status="QUESTION_ASKED", role="Cloud", level="Junior",
        interview_type="coding", language="es", created_at=now, updated_at=now,
    )
    assert (session.num_questions, session.current_question) == (1, 1)


@pytest.mark.parametrize("index", [0, 6])
def test_question_index_fuera_de_rango_es_invalido(index):
    with pytest.raises(ValidationError):
        Turn(type=TurnType.QUESTION, text="x", question_index=index)


def test_numero_de_turno_por_ronda_y_tipo():
    steps = [TurnType.QUESTION, TurnType.ANSWER, TurnType.FOLLOW_UP, TurnType.FOLLOWUP_ANSWER]
    numbers = [turn_number(k, t) for k in range(1, 6) for t in steps]
    assert numbers == list(range(1, 21))  # sin huecos ni repetidos, hasta 20 turnos


@pytest.mark.parametrize("score", [True, False])
def test_un_booleano_no_es_un_score_valido(score):
    with pytest.raises(ValidationError):
        Evaluation(**evaluation_data(claridad=criterion(score)))
