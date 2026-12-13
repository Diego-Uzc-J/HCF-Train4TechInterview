"""CORS de la aplicación.

API Gateway responde los preflight (OPTIONS) con el recurso CORS de SAM, pero las
respuestas reales las produce la Lambda, así que necesitan sus propias cabeceras.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Cabeceras que firma el navegador con SigV4 más las habituales.
ALLOWED_HEADERS = [
    "Authorization",
    "Content-Type",
    "X-Amz-Date",
    "X-Amz-Security-Token",
    "X-Amz-Content-Sha256",
    "X-Amz-User-Agent",
]
# Retry-After lo necesita el frontend para mostrar cuánto falta de un bloqueo o límite.
EXPOSED_HEADERS = ["Retry-After"]


def parse_origins(raw: str) -> list[str]:
    """Orígenes permitidos, separados por comas. Nunca acepta el comodín `*`."""
    origins = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    return [o for o in origins if o != "*"]


def add_cors(app: FastAPI, raw_origins: str) -> list[str]:
    """Añade el middleware si hay orígenes configurados. Devuelve los orígenes activos."""
    origins = parse_origins(raw_origins)
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=ALLOWED_HEADERS,
            expose_headers=EXPOSED_HEADERS,
            max_age=600,
        )
    return origins
