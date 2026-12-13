"""Logs estructurados (JSON) con `request_id` y `session_id`, y registro de cada petición.

Los módulos siguen escribiendo líneas `evento clave=valor ...`; el formateador las convierte en
JSON (`event` más un campo por cada `clave=valor`) y añade el contexto de la petición. Así
CloudWatch Logs Insights y los filtros de métricas trabajan con campos, sin cambiar cada módulo.

Nunca se registra el texto del usuario ni del modelo (RS3.2). El usuario aparece como un hash corto.
"""
import contextvars
import hashlib
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
session_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("session_id", default=None)

_KEY_VALUE = re.compile(r"(\w+)=(\S*)")
_SESSION_PATH = re.compile(r"^/sessions/([A-Za-z0-9_-]{1,64})(?=/|$)")
# Campos que fija el formateador; un `clave=valor` del mensaje no puede sustituirlos.
_RESERVED = {"timestamp", "level", "logger", "event", "message", "request_id"}

access_logger = logging.getLogger("app.access")


def _convert(value: str):
    """Valores simples con su tipo, para poder filtrar y sumar en CloudWatch."""
    if value in ("True", "False"):
        return value == "True"
    if value in ("None", ""):
        return None
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    return value


def parse_message(message: str) -> tuple[str, dict]:
    """`"guardrail_blocked stage=INPUT counted=True"` -> (`guardrail_blocked`, {stage, counted})."""
    first, _, rest = message.partition(" ")
    if "=" in first:
        return "log", {k: _convert(v) for k, v in _KEY_VALUE.findall(message)}
    return first, {k: _convert(v) for k, v in _KEY_VALUE.findall(rest)}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        event, fields = parse_message(message)
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": event,
            "request_id": request_id_var.get(),
        }
        session_id = session_id_var.get()
        if session_id:
            payload["session_id"] = session_id
        for key, value in fields.items():
            if key not in _RESERVED:
                payload[key] = value
        # El texto completo solo si no se pudo descomponer (p. ej. mensajes de bibliotecas).
        if not fields:
            payload["message"] = message
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str = "INFO", json_logs: bool = True) -> None:
    """Fija el nivel y, si `json_logs`, deja el registro raíz escribiendo JSON. Idempotente."""
    root = logging.getLogger()
    root.setLevel(level)
    if not json_logs:
        return
    # Lambda ya instala un manejador en el registro raíz: se reutiliza y solo se cambia su formato.
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
    for handler in root.handlers:
        if isinstance(handler.formatter, JsonFormatter):
            continue
        handler.setFormatter(JsonFormatter())


def user_hash(user_id: str | None) -> str | None:
    """Identificador corto y no reversible para correlacionar logs sin guardar la identidad."""
    return hashlib.sha256(user_id.encode()).hexdigest()[:12] if user_id else None


def route_and_session(path: str) -> tuple[str, str | None]:
    """Ruta sin identificadores (para agrupar) y `session_id` si la ruta es de una sesión."""
    match = _SESSION_PATH.match(path)
    if not match:
        return (path if path in ("/health", "/sessions") else "/otra"), None
    return "/sessions/{id}" + path[match.end():], match.group(1)


class ObservabilityMiddleware:
    """Middleware ASGI: fija `request_id` y `session_id` y registra una línea por petición.

    `request_id` es el de API Gateway (el mismo que aparece en la cabecera `x-amzn-requestid`),
    para poder seguir una petición entre los dos servicios.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        event = scope.get("aws.event") or {}
        context = scope.get("aws.context")
        request_context = event.get("requestContext") or {}
        request_id = (
            request_context.get("requestId")
            or getattr(context, "aws_request_id", None)
            or uuid.uuid4().hex
        )
        route, session_id = route_and_session(scope.get("path", ""))
        identity = request_context.get("identity") or {}
        request_token = request_id_var.set(request_id)
        session_token = session_id_var.set(session_id)
        status = {"code": 500}
        started = time.perf_counter()

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            access_logger.info(
                "request_completed method=%s route=%s status=%d duration_ms=%d user=%s",
                scope.get("method", "-"),
                route.replace(" ", ""),
                status["code"],
                int((time.perf_counter() - started) * 1000),
                user_hash(identity.get("cognitoIdentityId")),
            )
            request_id_var.reset(request_token)
            session_id_var.reset(session_token)
