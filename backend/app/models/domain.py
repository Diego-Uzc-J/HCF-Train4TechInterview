"""Modelos de dominio: sesión, turnos y evaluación."""
from datetime import datetime
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    computed_field,
    field_validator,
)

from app.models.enums import (
    ALLOWED_NUM_QUESTIONS,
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
    # 1 es la opción rápida (RF1.5).
    num_questions: int = 1

    @field_validator("num_questions", mode="before")
    @classmethod
    def _check_num_questions(cls, value: object) -> int:
        # Estricto: solo enteros JSON. Rechaza "5", 5.0 y true (que Python trata como 1).
        if type(value) is not int or value not in ALLOWED_NUM_QUESTIONS:
            allowed = " o ".join(str(n) for n in ALLOWED_NUM_QUESTIONS)
            raise ValueError(f"num_questions debe ser {allowed}")
        return value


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
    num_questions: int = 1
    current_question: int = 1
    source_ip: str | None = None
    user_agent: str | None = None
    created_at: datetime
    updated_at: datetime


class Turn(BaseModel):
    """Un turno de la conversación (RP1.2)."""

    model_config = ConfigDict(extra="ignore")

    type: TurnType
    text: NonEmptyText
    # Ronda a la que pertenece el turno (1 a 5). El repositorio la fija al guardar.
    question_index: int = Field(default=1, ge=1, le=5)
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

    @field_validator("score", mode="before")
    @classmethod
    def _score_is_not_bool(cls, value: object) -> object:
        # Python trata True como 1: un `true` del modelo no es un puntaje válido.
        if isinstance(value, bool):
            raise ValueError("score debe ser un entero de 1 a 10")
        return value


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


class EvaluationMetadata(BaseModel):
    """Datos de la generación de la evaluación que se guardan en el ítem EVAL (RP1.3).

    Los tokens y la latencia suman todos los intentos.
    """

    model_id: str
    prompt_version: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    latency_ms: int = Field(ge=0)
    attempts: int = Field(default=1, ge=1)


class SessionDetail(BaseModel):
    session: Session
    turns: list[Turn]
    evaluation: Evaluation | None = None
