"""Modelos de dominio: sesión, turnos y evaluación."""
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, computed_field

from app.models.enums import (
    InterviewType,
    Language,
    Level,
    Role,
    SessionStatus,
    TurnType,
)

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SessionConfig(BaseModel):
    """Parámetros que elige el usuario al crear una sesión (RF1, RF4)."""

    model_config = ConfigDict(extra="forbid")

    role: Role
    level: Level
    interview_type: InterviewType
    language: Language = Language.ES


class AnswerRequest(BaseModel):
    """Cuerpo de las respuestas del usuario. El límite de longitud es configurable
    (`MAX_ANSWER_CHARS`) y se comprueba en el endpoint."""

    model_config = ConfigDict(extra="forbid")

    answer: NonEmptyText


class Session(BaseModel):
    """Ítem META de una sesión."""

    model_config = ConfigDict(extra="ignore")

    session_id: str
    user_id: str
    status: SessionStatus
    role: Role
    level: Level
    interview_type: InterviewType
    language: Language
    source_ip: str | None = None
    user_agent: str | None = None
    created_at: datetime
    updated_at: datetime


class Turn(BaseModel):
    """Un turno de la conversación (RP1.2)."""

    model_config = ConfigDict(extra="ignore")

    type: TurnType
    text: NonEmptyText
    prompt: str | None = None
    prompt_version: str | None = None
    model_id: str | None = None
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    latency_ms: int | None = Field(default=None, ge=0)
    guardrail_result: dict[str, Any] | None = None
    created_at: datetime | None = None


class CriterionScore(BaseModel):
    score: int = Field(ge=1, le=10)
    feedback: NonEmptyText


class Evaluation(BaseModel):
    """Evaluación final (RF3). `puntaje_global` lo calcula el Sistema."""

    model_config = ConfigDict(extra="ignore")

    claridad: CriterionScore
    complejidad: CriterionScore
    casos_borde: CriterionScore
    comunicacion: CriterionScore
    resumen: NonEmptyText

    @computed_field  # type: ignore[prop-decorator]
    @property
    def puntaje_global(self) -> float:
        scores = [
            self.claridad.score,
            self.complejidad.score,
            self.casos_borde.score,
            self.comunicacion.score,
        ]
        return round(sum(scores) / len(scores), 1)


class SessionDetail(BaseModel):
    session: Session
    turns: list[Turn]
    evaluation: Evaluation | None = None
