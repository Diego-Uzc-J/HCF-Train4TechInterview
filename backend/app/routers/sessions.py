from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dependencies import (
    RequestIdentity,
    get_identity,
    get_metered_evaluation_llm,
    get_metered_llm,
    get_rate_limiter,
    get_repository,
    get_request_guard,
    require_not_blocked,
)
from app.guardrails.request_guard import RequestGuard
from app.models.domain import AnswerRequest, Evaluation, SessionConfig
from app.models.enums import SessionStatus
from app.models.responses import SessionDetailResponse, SessionList, SessionSummary, TurnView
from app.repositories.errors import SessionNotFound
from app.repositories.rate_repo import SESSIONS, RateLimiter
from app.repositories.sessions_repo import SessionRepository
from app.services import interview
from app.services.metered_llm import MeteredLLM

# Un usuario bloqueado recibe 403 en todas las rutas de sesiones (RS3.4).
router = APIRouter(
    prefix="/sessions", tags=["sessions"], dependencies=[Depends(require_not_blocked)]
)

# Los identificadores de sesión son uuid4 en hexadecimal.
SessionId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class SessionCreated(BaseModel):
    session_id: str
    question: str
    question_number: int
    total_questions: int


class FollowUp(BaseModel):
    follow_up: str


class FollowUpAnswerResponse(BaseModel):
    """Ronda intermedia: `question`, `question_number` y `total_questions`.
    Última ronda: `evaluation`. Los campos sin valor se omiten de la respuesta."""

    status: SessionStatus
    question: str | None = None
    question_number: int | None = None
    total_questions: int | None = None
    evaluation: Evaluation | None = None


def _check_answer_length(answer: str, settings: Settings) -> None:
    if len(answer) > settings.max_answer_chars:
        raise HTTPException(
            status_code=422,
            detail=f"La respuesta supera el máximo de {settings.max_answer_chars} caracteres",
        )


@router.post("", response_model=SessionCreated, status_code=201)
def create_session(
    config: SessionConfig,
    identity: RequestIdentity = Depends(get_identity),
    repo: SessionRepository = Depends(get_repository),
    llm: MeteredLLM = Depends(get_metered_llm),
    guard: RequestGuard = Depends(get_request_guard),
    limiter: RateLimiter = Depends(get_rate_limiter),
) -> SessionCreated:
    # Límite de sesiones por hora, antes de llamar al modelo (RS4.1). Se cuenta aunque
    # la creación falle después, para acotar el gasto.
    limiter.consume(identity.user_id, SESSIONS)
    session, question = interview.start_interview(
        repo,
        llm,
        guard,
        user_id=identity.user_id,
        config=config,
        source_ip=identity.source_ip,
        user_agent=identity.user_agent,
    )
    return SessionCreated(
        session_id=session.session_id,
        question=question,
        question_number=session.current_question,
        total_questions=session.num_questions,
    )


@router.post("/{session_id}/answer", response_model=FollowUp)
def answer(
    session_id: SessionId,
    body: AnswerRequest,
    identity: RequestIdentity = Depends(get_identity),
    settings: Settings = Depends(get_settings),
    repo: SessionRepository = Depends(get_repository),
    llm: MeteredLLM = Depends(get_metered_llm),
    guard: RequestGuard = Depends(get_request_guard),
) -> FollowUp:
    _check_answer_length(body.answer, settings)
    follow_up = interview.answer_question(
        repo, llm, guard, identity.user_id, session_id, body.answer
    )
    return FollowUp(follow_up=follow_up)


@router.post(
    "/{session_id}/follow-up-answer",
    response_model=FollowUpAnswerResponse,
    response_model_exclude_none=True,
)
def follow_up_answer(
    session_id: SessionId,
    body: AnswerRequest,
    identity: RequestIdentity = Depends(get_identity),
    settings: Settings = Depends(get_settings),
    repo: SessionRepository = Depends(get_repository),
    llm: MeteredLLM = Depends(get_metered_llm),
    evaluation_llm: MeteredLLM = Depends(get_metered_evaluation_llm),
    guard: RequestGuard = Depends(get_request_guard),
) -> FollowUpAnswerResponse:
    _check_answer_length(body.answer, settings)
    result = interview.answer_followup(
        repo, llm, evaluation_llm, guard, settings, identity.user_id, session_id, body.answer
    )
    return FollowUpAnswerResponse(
        status=result.status,
        question=result.question,
        question_number=result.question_number,
        total_questions=result.total_questions,
        evaluation=result.evaluation,
    )


@router.get("", response_model=SessionList)
def list_sessions(
    limit: int = Query(default=50, ge=1, le=100),
    identity: RequestIdentity = Depends(get_identity),
    repo: SessionRepository = Depends(get_repository),
) -> SessionList:
    """Sesiones del usuario, de la más reciente a la más antigua (RF5.1)."""
    sessions = repo.list_sessions(identity.user_id, limit=limit)
    return SessionList(sessions=[SessionSummary.model_validate(s) for s in sessions])


@router.get("/{session_id}", response_model=SessionDetailResponse)
def get_session(
    session_id: SessionId,
    identity: RequestIdentity = Depends(get_identity),
    repo: SessionRepository = Depends(get_repository),
) -> SessionDetailResponse:
    """Detalle de una sesión propia, con turnos y evaluación si existe (RF5.2, RF5.3)."""
    detail = repo.get_detail(identity.user_id, session_id)
    if detail is None:
        raise SessionNotFound(session_id)
    summary = SessionSummary.model_validate(detail.session)
    return SessionDetailResponse(
        **summary.model_dump(),
        turns=[TurnView.model_validate(t) for t in detail.turns],
        evaluation=detail.evaluation,
    )
