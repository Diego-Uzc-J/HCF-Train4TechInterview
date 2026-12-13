"""Dependencias de FastAPI (sustituibles en pruebas con `dependency_overrides`)."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.guardrails.bedrock_guardrail import BedrockGuardrail, get_bedrock_guardrail
from app.guardrails.request_guard import RequestGuard
from app.repositories.dynamodb import get_table
from app.repositories.rate_repo import RateLimiter
from app.repositories.security_repo import SecurityRepository
from app.repositories.sessions_repo import SessionRepository
from app.services.metered_llm import MeteredLLM
from app.services.bedrock_client import (
    BedrockClient,
    get_bedrock_client,
    get_evaluation_client,
)

DEV_USER_ID = "dev-user"


@dataclass(frozen=True)
class RequestIdentity:
    user_id: str
    source_ip: str | None
    user_agent: str | None


def get_identity(
    request: Request, settings: Settings = Depends(get_settings)
) -> RequestIdentity:
    """Identidad del llamante, tomada del evento firmado por API Gateway (RS1.4).

    Nunca se lee del cuerpo ni de cabeceras enviadas por el cliente.
    """
    event = request.scope.get("aws.event") or {}
    identity = (event.get("requestContext") or {}).get("identity") or {}

    user_id = identity.get("cognitoIdentityId")
    # El Identity Pool no admite identidades anónimas; esto es una segunda barrera.
    auth_type = identity.get("cognitoAuthenticationType")
    if user_id and auth_type not in (None, "authenticated"):
        raise HTTPException(status_code=403, detail="Acceso denegado")
    if user_id:
        return RequestIdentity(
            user_id=user_id,
            source_ip=identity.get("sourceIp"),
            user_agent=identity.get("userAgent"),
        )

    if settings.allow_dev_identity:
        return RequestIdentity(
            user_id=DEV_USER_ID,
            source_ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
        )

    raise HTTPException(status_code=403, detail="Acceso denegado")


def get_repository(settings: Settings = Depends(get_settings)) -> SessionRepository:
    return SessionRepository(get_table(), ttl_days=settings.ttl_days)


def get_llm() -> BedrockClient:
    return get_bedrock_client()


def get_evaluation_llm() -> BedrockClient:
    return get_evaluation_client()


def get_guardrail() -> BedrockGuardrail:
    return get_bedrock_guardrail()


def get_security_repository(settings: Settings = Depends(get_settings)) -> SecurityRepository:
    return SecurityRepository(
        get_table(),
        ttl_days=settings.ttl_days,
        max_attempts=settings.block_max_attempts,
        block_seconds=settings.block_duration_seconds,
        window_seconds=settings.block_attempt_window_seconds,
    )


def get_request_guard(
    identity: RequestIdentity = Depends(get_identity),
    guardrail: BedrockGuardrail = Depends(get_guardrail),
    security: SecurityRepository = Depends(get_security_repository),
    settings: Settings = Depends(get_settings),
) -> RequestGuard:
    return RequestGuard(
        user_id=identity.user_id,
        source_ip=identity.source_ip,
        guardrail=guardrail,
        security=security,
        summary_chars=settings.security_summary_chars,
    )


def require_not_blocked(guard: RequestGuard = Depends(get_request_guard)) -> None:
    """Dependencia de todas las rutas de sesiones: un usuario bloqueado recibe 403 (RS3.4)."""
    guard.ensure_not_blocked()


def get_rate_limiter(settings: Settings = Depends(get_settings)) -> RateLimiter:
    return RateLimiter(
        get_table(),
        max_sessions=settings.rate_max_sessions_per_hour,
        max_model_calls=settings.rate_max_model_calls_per_hour,
    )


def get_metered_llm(
    identity: RequestIdentity = Depends(get_identity),
    inner: BedrockClient = Depends(get_llm),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> MeteredLLM:
    return MeteredLLM(inner, limiter, identity.user_id)


def get_metered_evaluation_llm(
    identity: RequestIdentity = Depends(get_identity),
    inner: BedrockClient = Depends(get_evaluation_llm),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> MeteredLLM:
    return MeteredLLM(inner, limiter, identity.user_id)
