"""Dependencias de FastAPI (sustituibles en pruebas con `dependency_overrides`)."""
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from app.config import Settings, get_settings
from app.repositories.dynamodb import get_table
from app.repositories.sessions_repo import SessionRepository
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
