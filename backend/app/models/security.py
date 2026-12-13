"""Modelos de seguridad: eventos y estado de bloqueo (RP2)."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class SecurityEvent(BaseModel):
    """Un bloqueo del guardrail. `summary` es una versión truncada de la entrada."""

    model_config = ConfigDict(extra="ignore")

    stage: str  # INPUT | OUTPUT
    categories: list[str]
    summary: str
    source_ip: str | None = None
    session_id: str | None = None
    # Solo los intentos de inyección cuentan para el bloqueo (RS3.3).
    counts_as_attempt: bool = False
    created_at: datetime | None = None


class BlockState(BaseModel):
    attempts: int = 0
    blocked_until: datetime | None = None
