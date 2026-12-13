"""Configuración de la aplicación, leída de variables de entorno."""
import os
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    # Modelo de Bedrock (Nova Lite por defecto, vía inference profile "us.")
    bedrock_model_id: str = "us.amazon.nova-lite-v1:0"
    # Guardrail de Bedrock (lo crea la plantilla SAM)
    guardrail_id: str = ""
    guardrail_version: str = "DRAFT"
    # Bloqueo temporal tras intentos de inyección (RS3.3): N intentos dentro de la
    # ventana bloquean al usuario durante `block_duration_seconds`.
    block_max_attempts: int = 3
    block_duration_seconds: int = 3600
    block_attempt_window_seconds: int = 86400
    # Caracteres de la entrada que se guardan en el evento de seguridad (RS3.2)
    security_summary_chars: int = 200
    # Límites de uso por usuario y por hora (RS4)
    rate_max_sessions_per_hour: int = 10
    rate_max_model_calls_per_hour: int = 60
    # Orígenes permitidos por CORS, separados por comas (el del frontend). Vacío = sin CORS.
    cors_allow_origins: str = ""
    # Tabla DynamoDB (se crea en la Task 2)
    table_name: str = ""
    # Retención de ítems con IP, en días
    ttl_days: int = 30
    # Longitud máxima de las respuestas del usuario (RS2.1)
    max_answer_chars: int = 4000
    # Tamaño máximo de la transcripción que se envía a la evaluación (RF3.4)
    max_transcript_chars: int = 24000
    log_level: str = "INFO"
    # Logs en JSON. Por defecto solo dentro de Lambda; LOG_JSON=true/false lo fuerza.
    log_json: bool = Field(default_factory=lambda: "AWS_LAMBDA_FUNCTION_NAME" in os.environ)
    # Solo para desarrollo local: permite operar sin identidad de Cognito usando
    # un usuario fijo. NO se define en la plantilla SAM, así que en AWS queda en False.
    allow_dev_identity: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
