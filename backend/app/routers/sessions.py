from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel

from app.config import Settings, get_settings
from app.dependencies import RequestIdentity, get_identity, get_llm, get_repository
from app.models.domain import AnswerRequest, SessionConfig
from app.models.enums import SessionStatus
from app.repositories.sessions_repo import SessionRepository
from app.services import interview
from app.services.bedrock_client import BedrockClient

router = APIRouter(prefix="/sessions", tags=["sessions"])

# Los identificadores de sesión son uuid4 en hexadecimal.
SessionId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


class SessionCreated(BaseModel):
    session_id: str
    question: str
    question_number: int
    total_questions: int


class FollowUp(BaseModel):
    follow_up: str


class NextQuestionResponse(BaseModel):
    status: SessionStatus
    question: str
    question_number: int
    total_questions: int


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
    llm: BedrockClient = Depends(get_llm),
) -> SessionCreated:
    session, question = interview.start_interview(
        repo,
        llm,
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
    llm: BedrockClient = Depends(get_llm),
) -> FollowUp:
    _check_answer_length(body.answer, settings)
    follow_up = interview.answer_question(
        repo, llm, identity.user_id, session_id, body.answer
    )
    return FollowUp(follow_up=follow_up)


@router.post("/{session_id}/follow-up-answer", response_model=NextQuestionResponse)
def follow_up_answer(
    session_id: SessionId,
    body: AnswerRequest,
    identity: RequestIdentity = Depends(get_identity),
    settings: Settings = Depends(get_settings),
    repo: SessionRepository = Depends(get_repository),
    llm: BedrockClient = Depends(get_llm),
) -> NextQuestionResponse:
    _check_answer_length(body.answer, settings)
    result = interview.answer_followup(repo, llm, identity.user_id, session_id, body.answer)
    return NextQuestionResponse(
        status=result.status,
        question=result.question,
        question_number=result.question_number,
        total_questions=result.total_questions,
    )
