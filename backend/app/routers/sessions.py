from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.dependencies import RequestIdentity, get_identity, get_llm, get_repository
from app.models.domain import SessionConfig
from app.repositories.sessions_repo import SessionRepository
from app.services import interview
from app.services.bedrock_client import BedrockClient

router = APIRouter(prefix="/sessions", tags=["sessions"])


class SessionCreated(BaseModel):
    session_id: str
    question: str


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
    return SessionCreated(session_id=session.session_id, question=question)
