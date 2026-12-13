"""Configuración de la aplicación, leída de variables de entorno."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="", extra="ignore")

    # Modelo de Bedrock (Nova Lite por defecto, vía inference profile "us.")
    bedrock_model_id: str = "us.amazon.nova-lite-v1:0"
    # Guardrail de Bedrock (se crea en la Task 6)
    guardrail_id: str = ""
    guardrail_version: str = "DRAFT"
    # Tabla DynamoDB (se crea en la Task 2)
    table_name: str = ""
    # Retención de ítems con IP, en días
    ttl_days: int = 30
    # Longitud máxima de las respuestas del usuario (RS2.1)
    max_answer_chars: int = 4000
    # Tamaño máximo de la transcripción que se envía a la evaluación (RF3.4)
    max_transcript_chars: int = 24000
    log_level: str = "INFO"
    # Solo para desarrollo local: permite operar sin identidad de Cognito usando
    # un usuario fijo. NO se define en la plantilla SAM, así que en AWS queda en False.
    allow_dev_identity: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
