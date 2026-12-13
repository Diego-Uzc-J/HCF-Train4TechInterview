"""Comprueba que la plantilla SAM conserva la configuración de seguridad esperada."""
from pathlib import Path

import pytest
import yaml


class _Loader(yaml.SafeLoader):
    pass


# Las etiquetas de CloudFormation (!Ref, !Sub...) se cargan como datos simples.
_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)

TEMPLATE = yaml.load(  # noqa: S506 - cargador propio, solo para la plantilla del repo
    (Path(__file__).resolve().parents[2] / "template.yaml").read_text(encoding="utf-8"),
    Loader=_Loader,
)
GUARDRAIL = TEMPLATE["Resources"]["InterviewGuardrail"]["Properties"]


def test_el_guardrail_usa_el_nivel_standard_con_perfil_entre_regiones():
    assert GUARDRAIL["ContentPolicyConfig"]["ContentFiltersTierConfig"]["TierName"] == "STANDARD"
    assert GUARDRAIL["TopicPolicyConfig"]["TopicsTierConfig"]["TierName"] == "STANDARD"
    assert "GuardrailProfileArn" in GUARDRAIL["CrossRegionConfig"]


def test_el_filtro_de_prompt_attack_es_estricto_en_la_entrada_y_no_aplica_a_la_salida():
    filters = {f["Type"]: f for f in GUARDRAIL["ContentPolicyConfig"]["FiltersConfig"]}
    assert filters["PROMPT_ATTACK"]["InputStrength"] == "HIGH"
    assert filters["PROMPT_ATTACK"]["OutputStrength"] == "NONE"
    for kind in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"):
        assert filters[kind]["InputStrength"] in ("MEDIUM", "HIGH")
        assert filters[kind]["OutputStrength"] in ("MEDIUM", "HIGH")


def test_los_tres_temas_denegados_respetan_los_limites_del_servicio():
    topics = GUARDRAIL["TopicPolicyConfig"]["TopicsConfig"]
    assert [t["Name"] for t in topics] == [
        "TareasAjenasALaEntrevista", "RevelarInstrucciones", "ManipularLaEvaluacion",
    ]
    for topic in topics:
        assert topic["Type"] == "DENY"
        assert len(topic["Definition"]) <= 1000  # nivel Standard
        assert 1 <= len(topic["Examples"]) <= 5
        assert all(isinstance(e, str) and len(e) <= 100 for e in topic["Examples"])


def test_los_nombres_de_tema_son_validos_para_el_servicio():
    import re

    for topic in GUARDRAIL["TopicPolicyConfig"]["TopicsConfig"]:
        assert re.fullmatch(r"[0-9a-zA-Z_ !?.-]{1,100}", topic["Name"])


def test_la_lambda_recibe_el_guardrail_y_su_version():
    env = TEMPLATE["Globals"]["Function"]["Environment"]["Variables"]
    assert "GUARDRAIL_ID" in env and "GUARDRAIL_VERSION" in env


def test_el_rol_de_la_lambda_puede_aplicar_el_guardrail_y_sus_perfiles():
    statements = TEMPLATE["Resources"]["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
    apply = next(s for s in statements if s["Sid"] == "ApplyGuardrail")
    assert apply["Action"] == ["bedrock:ApplyGuardrail"]
    assert len(apply["Resource"]) == 4  # el guardrail y su perfil en tres regiones


@pytest.mark.parametrize("sid", ["InterviewTableAccess", "ApplyGuardrail", "InvokeNova"])
def test_las_politicas_de_la_lambda_no_usan_comodines_de_accion(sid):
    statements = TEMPLATE["Resources"]["ApiFunction"]["Properties"]["Policies"][0]["Statement"]
    statement = next(s for s in statements if s["Sid"] == sid)
    assert all("*" not in action for action in statement["Action"])
