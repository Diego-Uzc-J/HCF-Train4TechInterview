import boto3
import pytest
from botocore.stub import Stubber

from app.guardrails.bedrock_guardrail import (
    BedrockGuardrail,
    GuardrailError,
    GuardrailVerdict,
    get_bedrock_guardrail,
)
from app.services.bedrock_client import BedrockError

USAGE = {
    "topicPolicyUnits": 1, "contentPolicyUnits": 1, "wordPolicyUnits": 0,
    "sensitiveInformationPolicyUnits": 0, "sensitiveInformationPolicyFreeUnits": 0,
    "contextualGroundingPolicyUnits": 0,
}


def make(guardrail_id="gr-123", version="DRAFT"):
    raw = boto3.client("bedrock-runtime", region_name="us-east-2")
    return BedrockGuardrail(raw, guardrail_id, version), Stubber(raw)


def response(action="NONE", filters=(), topics=()):
    assessment = {}
    if filters:
        assessment["contentPolicy"] = {"filters": list(filters)}
    if topics:
        assessment["topicPolicy"] = {"topics": list(topics)}
    return {
        "usage": USAGE,
        "action": action,
        "outputs": [{"text": "bloqueado"}] if action != "NONE" else [],
        "assessments": [assessment] if assessment else [],
    }


def flt(kind, action="BLOCKED", confidence="HIGH"):
    return {"type": kind, "confidence": confidence, "filterStrength": "HIGH",
            "action": action, "detected": True}


def topic(name, action="BLOCKED"):
    return {"name": name, "type": "DENY", "action": action, "detected": True}


def test_envia_la_peticion_con_la_fuente_el_texto_y_la_version():
    guardrail, stub = make("gr-123", "7")
    expected = {
        "guardrailIdentifier": "gr-123",
        "guardrailVersion": "7",
        "source": "INPUT",
        "content": [{"text": {"text": "hola"}}],
        "outputScope": "INTERVENTIONS",
    }
    stub.add_response("apply_guardrail", response(), expected)
    with stub:
        verdict = guardrail.apply("INPUT", "hola")
    assert verdict.blocked is False


def test_usa_la_fuente_output_para_las_salidas_del_modelo():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response(), {
        "guardrailIdentifier": "gr-123", "guardrailVersion": "DRAFT", "source": "OUTPUT",
        "content": [{"text": {"text": "pregunta"}}], "outputScope": "INTERVENTIONS",
    })
    with stub:
        assert guardrail.apply("OUTPUT", "pregunta").source == "OUTPUT"


def test_sin_intervencion_no_hay_bloqueo_ni_categorias():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response())
    with stub:
        verdict = guardrail.apply("INPUT", "texto")
    assert (verdict.blocked, verdict.categories, verdict.counts_as_attempt) == (False, (), False)
    assert verdict.latency_ms >= 0


def test_prompt_attack_y_tema_denegado_cuentan_como_intento():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response(
        "GUARDRAIL_INTERVENED",
        filters=[flt("PROMPT_ATTACK"), flt("HATE", action="NONE")],
        topics=[topic("RevelarInstrucciones")],
    ))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert verdict.blocked is True
    assert verdict.categories == ("PROMPT_ATTACK", "TOPIC:RevelarInstrucciones")
    assert verdict.counts_as_attempt is True


def test_un_tema_denegado_solo_cuenta_como_intento():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response(
        "GUARDRAIL_INTERVENED", topics=[topic("TareasAjenasALaEntrevista")]
    ))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert verdict.categories == ("TOPIC:TareasAjenasALaEntrevista",)
    assert verdict.counts_as_attempt is True


def test_un_filtro_de_contenido_bloquea_pero_no_cuenta_como_intento():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response("GUARDRAIL_INTERVENED", filters=[flt("INSULTS")]))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert verdict.blocked is True
    assert verdict.categories == ("CONTENT:INSULTS",)
    assert verdict.counts_as_attempt is False


def test_las_detecciones_sin_accion_de_bloqueo_se_ignoran():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response(
        "GUARDRAIL_INTERVENED",
        filters=[flt("PROMPT_ATTACK", action="NONE"), flt("VIOLENCE")],
        topics=[topic("RevelarInstrucciones", action="NONE")],
    ))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert verdict.categories == ("CONTENT:VIOLENCE",)


def test_intervencion_sin_categoria_reconocible_se_bloquea_igualmente():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response("GUARDRAIL_INTERVENED"))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert (verdict.blocked, verdict.categories, verdict.counts_as_attempt) == (
        True, ("UNSPECIFIED",), False,
    )


def test_las_categorias_repetidas_se_unifican_conservando_el_orden():
    guardrail, stub = make()
    stub.add_response("apply_guardrail", response(
        "GUARDRAIL_INTERVENED", filters=[flt("INSULTS"), flt("INSULTS"), flt("PROMPT_ATTACK")]
    ))
    with stub:
        verdict = guardrail.apply("INPUT", "x")
    assert verdict.categories == ("CONTENT:INSULTS", "PROMPT_ATTACK")


def test_un_error_de_aws_falla_cerrado_sin_filtrar_el_texto():
    guardrail, stub = make()
    stub.add_client_error("apply_guardrail", service_error_code="ThrottlingException")
    with stub, pytest.raises(GuardrailError) as exc:
        guardrail.apply("INPUT", "TEXTO-SECRETO-DEL-USUARIO")
    assert "SECRETO" not in str(exc.value)
    assert isinstance(exc.value, BedrockError)  # se traduce a 502


def test_una_accion_desconocida_falla_cerrado():
    guardrail, stub = make()
    bad = response()
    bad["action"] = "NONE"
    stub.add_response("apply_guardrail", bad)
    with stub:
        assert guardrail.apply("INPUT", "x").blocked is False
    # Respuesta sin acción reconocible: se simula con un cliente falso.
    class Fake:
        def apply_guardrail(self, **kwargs):
            return {"action": "OTRA", "assessments": []}

    with pytest.raises(GuardrailError):
        BedrockGuardrail(Fake(), "gr-1").apply("INPUT", "x")


def test_sin_id_de_guardrail_falla_cerrado_sin_llamar_a_aws():
    class Boom:
        def apply_guardrail(self, **kwargs):
            raise AssertionError("no debe llamar a AWS")

    with pytest.raises(GuardrailError):
        BedrockGuardrail(Boom(), "").apply("INPUT", "x")


def test_el_registro_del_turno_incluye_fuente_accion_categorias_y_latencia():
    verdict = GuardrailVerdict("INPUT", True, ("PROMPT_ATTACK",), 321)
    assert verdict.as_record() == {
        "source": "INPUT", "action": "GUARDRAIL_INTERVENED",
        "categories": ["PROMPT_ATTACK"], "latency_ms": 321,
    }
    assert GuardrailVerdict("OUTPUT", False, (), 5).as_record()["action"] == "NONE"


def test_el_cliente_real_tiene_timeouts_acotados(monkeypatch):
    monkeypatch.setenv("GUARDRAIL_ID", "gr-xyz")
    from app.config import get_settings

    get_settings.cache_clear()
    get_bedrock_guardrail.cache_clear()
    try:
        config = get_bedrock_guardrail()._client.meta.config
        assert config.read_timeout == 6
        assert config.retries["total_max_attempts"] == 2
        assert get_bedrock_guardrail()._guardrail_id == "gr-xyz"
    finally:
        get_settings.cache_clear()
        get_bedrock_guardrail.cache_clear()
