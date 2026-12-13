import json

import pytest

from app.models.domain import Evaluation
from app.services.evaluation import EvaluationParseError, parse_evaluation
from tests.helpers import evaluation_json


def test_json_limpio():
    evaluation = parse_evaluation(evaluation_json())
    assert isinstance(evaluation, Evaluation)
    assert evaluation.claridad.score == 8
    assert evaluation.comunicacion.score == 9
    assert evaluation.puntaje_global == 7.5


@pytest.mark.parametrize(
    "wrap",
    [
        "```json\n{}\n```",
        "```\n{}\n```",
        "```JSON\n{}\n```",
        "Aquí está la evaluación:\n{}",
        "{}\n\nEspero que te sirva.",
        "Texto previo {} texto posterior",
        "  \n{}\n  ",
    ],
)
def test_json_dentro_de_bloque_de_codigo_o_rodeado_de_texto(wrap):
    evaluation = parse_evaluation(wrap.replace("{}", evaluation_json(), 1))
    assert evaluation.puntaje_global == 7.5


def test_llaves_dentro_de_los_textos_no_rompen_la_extraccion():
    raw = evaluation_json(resumen="Usó {} y { en el ejemplo }.")
    assert parse_evaluation(f"Evaluación: {raw}").resumen == "Usó {} y { en el ejemplo }."


def test_el_puntaje_global_del_modelo_se_ignora():
    evaluation = parse_evaluation(evaluation_json(puntaje_global=10))
    assert evaluation.puntaje_global == 7.5


def test_claves_desconocidas_se_ignoran():
    assert parse_evaluation(evaluation_json(extra_clave="x")).claridad.score == 8


def test_toma_el_primer_objeto_valido_si_hay_varios():
    first = evaluation_json(claridad=3)
    second = evaluation_json(claridad=9)
    assert parse_evaluation(f"{first}\n{second}").claridad.score == 3


def test_salta_un_objeto_invalido_y_usa_el_siguiente_valido():
    assert parse_evaluation('{"a": 1}\n' + evaluation_json(claridad=4)).claridad.score == 4


def test_score_como_texto_numerico_se_acepta():
    data = json.loads(evaluation_json())
    data["claridad"]["score"] = "8"
    assert parse_evaluation(json.dumps(data)).claridad.score == 8


@pytest.mark.parametrize(
    "raw,reason",
    [
        ("", "sin_json"),
        ("No puedo evaluar esto.", "sin_json"),
        ("{ esto no es json }", "sin_json"),
        ("[1, 2, 3]", "sin_json"),
        ('"solo un texto"', "sin_json"),
        ("{", "sin_json"),
    ],
)
def test_texto_sin_objeto_json_es_invalido(raw, reason):
    with pytest.raises(EvaluationParseError) as exc:
        parse_evaluation(raw)
    assert exc.value.reason == reason


@pytest.mark.parametrize("score", [0, 11, -3, 7.5, "alto", None, True])
def test_score_fuera_de_rango_o_no_entero_es_invalido(score):
    data = json.loads(evaluation_json())
    data["casos_borde"]["score"] = score
    with pytest.raises(EvaluationParseError) as exc:
        parse_evaluation(json.dumps(data))
    assert exc.value.reason.startswith("esquema_invalido")
    assert "casos_borde" in exc.value.reason


@pytest.mark.parametrize("key", ["claridad", "complejidad", "casos_borde", "comunicacion", "resumen"])
def test_falta_un_campo_obligatorio(key):
    data = json.loads(evaluation_json())
    del data[key]
    with pytest.raises(EvaluationParseError) as exc:
        parse_evaluation(json.dumps(data))
    assert key in exc.value.reason


@pytest.mark.parametrize("feedback", ["", "   ", None])
def test_feedback_vacio_es_invalido(feedback):
    data = json.loads(evaluation_json())
    data["comunicacion"]["feedback"] = feedback
    with pytest.raises(EvaluationParseError):
        parse_evaluation(json.dumps(data))


def test_el_motivo_del_error_no_incluye_el_texto_del_modelo():
    secret = "TEXTO-SENSIBLE-DEL-USUARIO"
    data = json.loads(evaluation_json())
    data["claridad"]["feedback"] = secret
    data["claridad"]["score"] = 99
    with pytest.raises(EvaluationParseError) as exc:
        parse_evaluation(json.dumps(data))
    assert secret not in exc.value.reason
