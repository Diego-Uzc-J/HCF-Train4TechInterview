"""Punto de entrada: aplicación FastAPI y handler de Lambda (Mangum)."""
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from mangum import Mangum

from app.config import get_settings
from app.cors import add_cors
from app.guardrails.request_guard import InputBlocked, UserBlocked
from app.repositories.errors import InvalidTransition, SessionNotFound
from app.repositories.rate_repo import RateLimitExceeded
from app.routers import health, sessions
from app.services.bedrock_client import BedrockError

settings = get_settings()
logging.getLogger().setLevel(settings.log_level)

app = FastAPI(title="Copiloto de Entrevistas Técnicas", version="0.1.0")
add_cors(app, settings.cors_allow_origins)
app.include_router(health.router)
app.include_router(sessions.router)


# Mensajes genéricos: no se exponen detalles internos al cliente.
@app.exception_handler(SessionNotFound)
async def session_not_found_handler(request: Request, exc: SessionNotFound):
    return JSONResponse(status_code=404, content={"detail": "Sesión no encontrada"})


@app.exception_handler(InvalidTransition)
async def invalid_transition_handler(request: Request, exc: InvalidTransition):
    return JSONResponse(
        status_code=409, content={"detail": "La sesión no admite esta operación en su estado actual"}
    )


@app.exception_handler(InputBlocked)
async def input_blocked_handler(request: Request, exc: InputBlocked):
    # Genérico: no revela categorías ni reglas del guardrail (RS3.1).
    return JSONResponse(
        status_code=400,
        content={"detail": "No se puede procesar ese mensaje. Responde la pregunta de la entrevista técnica."},
    )


@app.exception_handler(UserBlocked)
async def user_blocked_handler(request: Request, exc: UserBlocked):
    return JSONResponse(
        status_code=403,
        content={"detail": "Acceso temporalmente restringido. Inténtalo más tarde."},
        headers={"Retry-After": str(exc.retry_after)},
    )


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    # No revela cuál de los límites se alcanzó.
    return JSONResponse(
        status_code=429,
        content={"detail": "Has alcanzado el límite de uso. Inténtalo más tarde."},
        headers={"Retry-After": str(exc.retry_after)},
    )


@app.exception_handler(BedrockError)
async def bedrock_error_handler(request: Request, exc: BedrockError):
    return JSONResponse(
        status_code=502, content={"detail": "No se pudo generar la respuesta. Inténtalo de nuevo."}
    )


# lifespan="off": Lambda no necesita eventos de arranque/cierre de ASGI.
handler = Mangum(app, lifespan="off")
