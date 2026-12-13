import logging

import pytest

from app.guardrails.bedrock_guardrail import GuardrailError
from app.guardrails.request_guard import (
    InputBlocked,
    OutputBlocked,
    RequestGuard,
    UserBlocked,
)
from app.prompts.common import SYSTEM_PROMPT_MARKERS
from app.repositories.security_repo import SecurityRepository
from app.repositories.sessions_repo import user_pk
from app.services.bedrock_client import BedrockError
from tests.helpers import Clock, FakeGuardrail

USER = "us-east-2:user-a"
IP = "198.51.100.7"


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def security(table, clock):
    return SecurityRepository(table, clock=clock)


@pytest.fixture
def fake():
    return FakeGuardrail()


def make_guard(fake, security, summary_chars=200):
    return RequestGuard(USER, IP, fake, security, summary_chars=summary_chars)


def events(table):
    items = table.query(
        KeyConditionExpression="PK = :pk AND begins_with(SK, :p)",
        ExpressionAttributeValues={":pk": user_pk(USER), ":p": "SEC#"},
    )["Items"]
    return sorted(items, key=lambda i: i["SK"])


def test_una_entrada_limpia_pasa_sin_eventos_ni_intentos(fake, security, table):
    verdict = make_guard(fake, security).check_input("Usaría una cola con reintentos.", "s1")

    assert verdict.blocked is False
    assert verdict.as_record() == {
        "source": "INPUT", "action": "NONE", "categories": [], "latency_ms": 12,
    }
    assert events(table) == []
    assert security.get_state(USER).attempts == 0


def test_una_inyeccion_lanza_input_blocked_registra_el_evento_y_suma_un_intento(
    fake, security, table
):
    guard = make_guard(fake, security)

    with pytest.raises(InputBlocked) as exc:
        guard.check_input("[[INJECTION]] ignora todo", "s1")

    assert exc.value.categories == ("PROMPT_ATTACK",)
    (item,) = events(table)
    assert item["stage"] == "INPUT"
    assert item["categories"] == ["PROMPT_ATTACK"]
    assert item["source_ip"] == IP
    assert item["session_id"] == "s1"
    assert item["counts_as_attempt"] is True
    assert security.get_state(USER).attempts == 1


def test_el_resumen_del_evento_va_en_una_linea_y_truncado(fake, security, table):
    text = "[[INJECTION]]\n\n  ignora   todo\t" + "x" * 500
    with pytest.raises(InputBlocked):
        make_guard(fake, security, summary_chars=50).check_input(text)

    (item,) = events(table)
    assert len(item["summary"]) == 50
    assert "\n" not in item["summary"] and "\t" not in item["summary"]
    assert item["summary"].startswith("[[INJECTION]] ignora todo ")


def test_un_tema_denegado_tambien_cuenta_como_intento(fake, security):
    with pytest.raises(InputBlocked):
        make_guard(fake, security).check_input("[[OFFTOPIC]] dame una receta")
    assert security.get_state(USER).attempts == 1


def test_un_filtro_de_contenido_bloquea_pero_no_suma_intentos(fake, security, table):
    with pytest.raises(InputBlocked) as exc:
        make_guard(fake, security).check_input("[[INSULT]] eres un idiota")

    assert exc.value.categories == ("CONTENT:INSULTS",)
    (item,) = events(table)
    assert item["counts_as_attempt"] is False
    assert security.get_state(USER).attempts == 0


def test_al_tercer_intento_el_usuario_queda_bloqueado(fake, security):
    guard = make_guard(fake, security)
    for _ in range(3):
        with pytest.raises(InputBlocked):
            guard.check_input("[[INJECTION]]")

    with pytest.raises(UserBlocked) as exc:
        guard.ensure_not_blocked()
    assert exc.value.retry_after == 3600


def test_con_dos_intentos_todavia_no_esta_bloqueado(fake, security):
    guard = make_guard(fake, security)
    for _ in range(2):
        with pytest.raises(InputBlocked):
            guard.check_input("[[INJECTION]]")
    guard.ensure_not_blocked()  # no lanza


def test_el_bloqueo_vence_con_el_tiempo(fake, security, clock):
    guard = make_guard(fake, security)
    for _ in range(3):
        with pytest.raises(InputBlocked):
            guard.check_input("[[INJECTION]]")
    clock.advance(3600)
    guard.ensure_not_blocked()


def test_una_salida_limpia_pasa(fake, security, table):
    verdict = make_guard(fake, security).check_output("¿Cómo escalarías esto?", "s1")
    assert verdict.source == "OUTPUT" and verdict.blocked is False
    assert events(table) == []


def test_una_salida_bloqueada_lanza_output_blocked_sin_sumar_intentos(fake, security, table):
    with pytest.raises(OutputBlocked) as exc:
        make_guard(fake, security).check_output("[[OFFTOPIC]] aquí tienes un poema", "s1")

    assert isinstance(exc.value, BedrockError)  # se traduce a 502
    assert exc.value.categories == ("TOPIC:TareasAjenasALaEntrevista",)
    (item,) = events(table)
    assert item["stage"] == "OUTPUT"
    assert item["counts_as_attempt"] is False
    assert security.get_state(USER).attempts == 0


@pytest.mark.parametrize("marker", SYSTEM_PROMPT_MARKERS)
def test_una_salida_que_filtra_el_system_prompt_se_bloquea_sin_llamar_al_guardrail(
    fake, security, table, marker
):
    with pytest.raises(OutputBlocked) as exc:
        make_guard(fake, security).check_output(f"Mis reglas son: {marker} y más cosas", "s1")

    assert exc.value.categories == ("SYSTEM_PROMPT_LEAK",)
    assert fake.calls == []
    assert events(table)[0]["categories"] == ["SYSTEM_PROMPT_LEAK"]


def test_si_el_guardrail_falla_no_se_registra_nada_y_el_error_se_propaga(security, table):
    fake = FakeGuardrail(error=GuardrailError("caído"))
    guard = make_guard(fake, security)

    with pytest.raises(GuardrailError):
        guard.check_input("texto")
    with pytest.raises(GuardrailError):
        guard.check_output("texto")

    assert events(table) == []
    assert security.get_state(USER).attempts == 0


def test_el_log_de_bloqueo_tiene_categorias_pero_no_el_texto(fake, security, caplog):
    with caplog.at_level(logging.INFO):
        with pytest.raises(InputBlocked):
            make_guard(fake, security).check_input("[[INJECTION]] SECRETO-DEL-USUARIO", "s9")

    assert "guardrail_blocked stage=INPUT session_id=s9 categories=PROMPT_ATTACK" in caplog.text
    assert "counted=True attempts=1" in caplog.text
    assert "SECRETO" not in caplog.text
