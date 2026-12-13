"""Lógica de negocio de la entrevista."""
import logging

from app.models.domain import Session, SessionConfig, Turn
from app.models.enums import TurnType
from app.prompts import question
from app.repositories.sessions_repo import SessionRepository
from app.services.bedrock_client import BedrockClient

logger = logging.getLogger(__name__)


def start_interview(
    repo: SessionRepository,
    llm: BedrockClient,
    user_id: str,
    config: SessionConfig,
    source_ip: str | None,
    user_agent: str | None,
) -> tuple[Session, str]:
    """Genera la pregunta inicial y crea la sesión (RF1.1, RP1)."""
    user_prompt = question.build_user_prompt(config)
    response = llm.generate(question.SYSTEM_PROMPT, user_prompt)

    turn = Turn(
        type=TurnType.QUESTION,
        text=response.text,
        prompt=user_prompt,
        prompt_version=question.PROMPT_VERSION,
        model_id=response.model_id,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        latency_ms=response.latency_ms,
    )
    session = repo.create_session(
        user_id, config, turn, source_ip=source_ip, user_agent=user_agent
    )
    logger.info(
        "session_created session_id=%s model=%s latency_ms=%d input_tokens=%d output_tokens=%d",
        session.session_id,
        response.model_id,
        response.latency_ms,
        response.input_tokens,
        response.output_tokens,
    )
    return session, response.text
