"""Logs estructurados: formato JSON, contexto de la petición y ausencia de datos sensibles."""
import asyncio
import json
import logging

import pytest

from app.observability import (
    JsonFormatter,
    ObservabilityMiddleware,
    configure_logging,
    parse_message,
    request_id_var,
    route_and_session,
    session_id_var,
    user_hash,
)


def _record(message, *args, level=logging.INFO, name="app.test"):
    return logging.LogRecord(name, level, __file__, 1, message, args, None)


def test_un_mensaje_con_clave_valor_se_descompone_en_campos():
    event, fields = parse_message("guardrail_blocked stage=INPUT session_id=abc counted=True attempts=None n=3")
    assert event == "guardrail_blocked"
    assert fields == {"stage": "INPUT", "session_id": "abc", "counted": True, "attempts": None, "n": 3}


def test_el_formateador_emite_json_con_evento_y_contexto():
    token = request_id_var.set("req-1")
    session = session_id_var.set("sess-1")
    try:
        line = JsonFormatter().format(_record("model_call model=%s", "nova"))
    finally:
        request_id_var.reset(token)
        session_id_var.reset(session)
    data = json.loads(line)
    assert (data["event"], data["model"], data["request_id"], data["session_id"]) == ("model_call", "nova", "req-1", "sess-1")
    assert data["level"] == "INFO" and data["timestamp"].endswith("+00:00")
    assert "message" not in data


def test_un_mensaje_libre_se_conserva_en_message():
    data = json.loads(JsonFormatter().format(_record("hola mundo")))
    assert data["event"] == "hola" and data["message"] == "hola mundo"


def test_un_campo_del_mensaje_no_puede_sustituir_los_reservados():
    data = json.loads(JsonFormatter().format(_record("evento request_id=falso level=DEBUG")))
    assert data["request_id"] is None and data["level"] == "INFO"


def test_el_session_id_del_mensaje_prevalece_sobre_el_del_contexto():
    token = session_id_var.set("ctx")
    try:
        data = json.loads(JsonFormatter().format(_record("session_created session_id=nuevo")))
    finally:
        session_id_var.reset(token)
    assert data["session_id"] == "nuevo"


def test_las_excepciones_se_registran_con_traza():
    try:
        raise ValueError("x")
    except ValueError:
        import sys

        record = logging.LogRecord("app", logging.ERROR, __file__, 1, "unhandled_error type=ValueError", (), sys.exc_info())
    data = json.loads(JsonFormatter().format(record))
    assert "ValueError" in data["exception"]


def test_configure_logging_es_idempotente_y_formatea_los_manejadores_existentes():
    root = logging.getLogger()
    saved, level = root.handlers[:], root.level
    handler = logging.StreamHandler()
    root.handlers = [handler]  # aparta los manejadores de pytest para no cambiarles el formato
    try:
        configure_logging("INFO")
        configure_logging("INFO")
        assert isinstance(handler.formatter, JsonFormatter)
        assert root.handlers == [handler]
    finally:
        root.handlers, root.level = saved, level


def test_configure_logging_sin_json_no_toca_los_manejadores():
    root = logging.getLogger()
    saved, level = root.handlers[:], root.level
    handler = logging.StreamHandler()
    root.handlers = [handler]
    try:
        configure_logging("INFO", json_logs=False)
        assert not isinstance(handler.formatter, JsonFormatter)
    finally:
        root.handlers, root.level = saved, level


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/health", ("/health", None)),
        ("/sessions", ("/sessions", None)),
        ("/sessions/abc123", ("/sessions/{id}", "abc123")),
        ("/sessions/abc123/answer", ("/sessions/{id}/answer", "abc123")),
        ("/sessions/abc-1_2/follow-up-answer", ("/sessions/{id}/follow-up-answer", "abc-1_2")),
        ("/sessions/" + "a" * 65, ("/otra", None)),
        ("/sessions/a b", ("/otra", None)),
        ("/cualquier/cosa", ("/otra", None)),
    ],
)
def test_ruta_y_session_id(path, expected):
    assert route_and_session(path) == expected


def test_el_hash_de_usuario_es_corto_y_estable():
    assert user_hash("us-east-2:abc") == user_hash("us-east-2:abc")
    assert user_hash("us-east-2:abc") != user_hash("us-east-2:abd")
    assert len(user_hash("us-east-2:abc")) == 12 and "abc" not in user_hash("us-east-2:abc")
    assert user_hash(None) is None


def _call(app, scope):
    messages = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    loop = asyncio.new_event_loop()  # asyncio.run() dejaría sin bucle actual a otras pruebas
    try:
        loop.run_until_complete(ObservabilityMiddleware(app)(scope, receive, send))
    finally:
        loop.close()
    return messages


def _scope(path="/sessions/abc/answer"):
    return {
        "type": "http",
        "method": "POST",
        "path": path,
        "aws.event": {"requestContext": {"requestId": "apigw-123", "identity": {"cognitoIdentityId": "us-east-2:usuario"}}},
    }


def test_el_middleware_fija_el_contexto_y_registra_la_peticion(caplog):
    seen = {}

    async def app(scope, receive, send):
        seen["request_id"] = request_id_var.get()
        seen["session_id"] = session_id_var.get()
        await send({"type": "http.response.start", "status": 201, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    with caplog.at_level(logging.INFO, logger="app.access"):
        _call(app, _scope())
    assert seen == {"request_id": "apigw-123", "session_id": "abc"}
    assert request_id_var.get() is None and session_id_var.get() is None  # no se filtra a otras peticiones
    (record,) = [r for r in caplog.records if r.name == "app.access"]
    data = json.loads(JsonFormatter().format(record))
    assert (data["event"], data["method"], data["route"], data["status"]) == ("request_completed", "POST", "/sessions/{id}/answer", 201)
    assert data["user"] == user_hash("us-east-2:usuario")
    assert "usuario" not in json.dumps(data) and isinstance(data["duration_ms"], int)


def test_una_excepcion_se_registra_como_500_y_se_propaga(caplog):
    async def app(scope, receive, send):
        raise RuntimeError("fallo")

    with caplog.at_level(logging.INFO, logger="app.access"), pytest.raises(RuntimeError):
        _call(app, _scope("/sessions"))
    assert "status=500" in caplog.records[-1].getMessage()
    assert request_id_var.get() is None


def test_sin_request_id_de_api_gateway_se_genera_uno():
    seen = {}

    async def app(scope, receive, send):
        seen["id"] = request_id_var.get()
        await send({"type": "http.response.start", "status": 200, "headers": []})

    _call(app, {"type": "http", "method": "GET", "path": "/health"})
    assert seen["id"] and len(seen["id"]) == 32
