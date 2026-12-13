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
