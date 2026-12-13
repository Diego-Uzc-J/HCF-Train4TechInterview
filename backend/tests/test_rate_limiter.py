from datetime import UTC, datetime

import pytest

from app.repositories.rate_repo import (
    MODEL_CALLS,
    SESSIONS,
    RateLimiter,
    RateLimitExceeded,
    rate_sk,
)
from app.repositories.sessions_repo import user_pk
from app.services.bedrock_client import BedrockError
from app.services.metered_llm import MeteredLLM
from tests.helpers import Clock, FakeLLM

USER = "us-east-2:user-a"
OTHER = "us-east-2:user-b"


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def limiter(table, clock):
    return RateLimiter(table, max_sessions=3, max_model_calls=5, clock=clock)


def rate_item(table, user, now):
    return table.get_item(Key={"PK": user_pk(user), "SK": rate_sk(now)}).get("Item")


def test_la_clave_del_contador_es_la_hora_utc():
    assert rate_sk(datetime(2026, 1, 15, 9, 59, 59, tzinfo=UTC)) == "RATE#2026011509"
    assert rate_sk(datetime(2026, 12, 31, 23, 0, tzinfo=UTC)) == "RATE#2026123123"


def test_cada_uso_devuelve_el_acumulado_de_la_hora(limiter):
    assert [limiter.consume(USER, SESSIONS) for _ in range(3)] == [1, 2, 3]


def test_el_uso_que_supera_el_maximo_lanza_rate_limit_exceeded(limiter):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    with pytest.raises(RateLimitExceeded) as exc:
        limiter.consume(USER, SESSIONS)
    assert exc.value.kind == SESSIONS
    assert exc.value.retry_after == 3600  # el reloj marca las 12:00:00 en punto


def test_el_uso_rechazado_no_incrementa_el_contador(limiter, table, clock):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    for _ in range(4):
        with pytest.raises(RateLimitExceeded):
            limiter.consume(USER, SESSIONS)
    assert int(rate_item(table, USER, clock())[SESSIONS]) == 3


def test_los_dos_contadores_son_independientes(limiter, table, clock):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    # Las sesiones están agotadas, las llamadas al modelo no.
    assert [limiter.consume(USER, MODEL_CALLS) for _ in range(5)] == [1, 2, 3, 4, 5]
    with pytest.raises(RateLimitExceeded) as exc:
        limiter.consume(USER, MODEL_CALLS)
    assert exc.value.kind == MODEL_CALLS
    item = rate_item(table, USER, clock())
    assert (int(item[SESSIONS]), int(item[MODEL_CALLS])) == (3, 5)


def test_el_limite_es_por_usuario(limiter):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    assert limiter.consume(OTHER, SESSIONS) == 1


def test_retry_after_son_los_segundos_hasta_la_hora_siguiente(limiter, clock):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    clock.advance(25 * 60 + 30)  # 12:25:30
    with pytest.raises(RateLimitExceeded) as exc:
        limiter.consume(USER, SESSIONS)
    assert exc.value.retry_after == 34 * 60 + 30


def test_un_segundo_antes_de_la_hora_retry_after_es_1(limiter, clock):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    clock.advance(3599)
    with pytest.raises(RateLimitExceeded) as exc:
        limiter.consume(USER, SESSIONS)
    assert exc.value.retry_after == 1


def test_al_cambiar_de_hora_el_contador_empieza_de_cero(limiter, clock):
    for _ in range(3):
        limiter.consume(USER, SESSIONS)
    clock.advance(3600)  # 13:00:00
    assert limiter.consume(USER, SESSIONS) == 1


def test_el_item_tiene_ttl_de_dos_horas_y_tipo(limiter, table, clock):
    limiter.consume(USER, SESSIONS)
    item = rate_item(table, USER, clock())
    assert int(item["ttl"]) == int(clock().timestamp()) + 2 * 3600
    assert item["item_type"] == "RATE"


def test_un_tipo_desconocido_se_rechaza(limiter):
    with pytest.raises(ValueError):
        limiter.consume(USER, "otra_cosa")


def test_con_el_limite_exacto_se_permiten_exactamente_n_usos(table, clock):
    limiter = RateLimiter(table, max_sessions=10, max_model_calls=1, clock=clock)
    results = []
    for _ in range(15):
        try:
            limiter.consume(USER, SESSIONS)
            results.append("ok")
        except RateLimitExceeded:
            results.append("limite")
    assert results.count("ok") == 10 and results.count("limite") == 5


# ---------- MeteredLLM ----------


def test_cada_llamada_al_modelo_cuenta_antes_de_hacerse(table, clock):
    limiter = RateLimiter(table, max_model_calls=2, clock=clock)
    inner = FakeLLM(text="hola")
    metered = MeteredLLM(inner, limiter, USER)

    assert metered.generate("s", "u").text == "hola"
    assert metered.generate("s", "u").text == "hola"
    with pytest.raises(RateLimitExceeded):
        metered.generate("s", "u")
    assert len(inner.calls) == 2  # la tercera no llegó al modelo


def test_el_cliente_medido_expone_model_id_y_los_argumentos(table, clock):
    inner = FakeLLM()
    metered = MeteredLLM(inner, RateLimiter(table, clock=clock), USER)
    metered.generate("s", "u", max_tokens=123, temperature=0.1)
    assert metered.model_id == "us.amazon.nova-lite-v1:0"
    assert inner.kwargs == [{"max_tokens": 123, "temperature": 0.1}]


def test_una_llamada_que_falla_tambien_cuenta(table, clock):
    limiter = RateLimiter(table, max_model_calls=5, clock=clock)
    metered = MeteredLLM(FakeLLM(error=BedrockError("falla")), limiter, USER)
    with pytest.raises(BedrockError):
        metered.generate("s", "u")
    assert int(rate_item(table, USER, clock())[MODEL_CALLS]) == 1
