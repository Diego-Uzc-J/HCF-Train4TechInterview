"""Punto de entrada: aplicación FastAPI y handler de Lambda (Mangum)."""
import logging

from fastapi import FastAPI
from mangum import Mangum

from app.config import get_settings
from app.routers import health

settings = get_settings()
logging.getLogger().setLevel(settings.log_level)

app = FastAPI(title="Copiloto de Entrevistas Técnicas", version="0.1.0")
app.include_router(health.router)

# lifespan="off": Lambda no necesita eventos de arranque/cierre de ASGI.
handler = Mangum(app, lifespan="off")
