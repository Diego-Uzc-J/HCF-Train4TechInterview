"""Modelos de respuesta de la API de lectura.

Solo incluyen lo que necesita el cliente. Se excluyen a propósito el usuario, la IP,
el user agent, los prompts, el modelo, los tokens, la latencia y el resultado del
guardrail (RF5.4): se guardan para auditoría, no se exponen.
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.domain import Evaluation
from app.models.enums import (
    InterviewType,
    Language,
    Level,
    Role,
    SessionStatus,
    TurnType,
)


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    status: SessionStatus
    role: Role
    level: Level
    interview_type: InterviewType
    language: Language
    num_questions: int
    current_question: int
    created_at: datetime
    updated_at: datetime


class SessionList(BaseModel):
    sessions: list[SessionSummary]


class TurnView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    question_index: int
    type: TurnType
    text: str
    created_at: datetime | None = None


class SessionDetailResponse(SessionSummary):
    turns: list[TurnView]
    evaluation: Evaluation | None = None
