"""Lógica de negocio de la entrevista."""
import logging

from app.models.domain import Session, SessionConfig, Turn
from app.models.enums import SessionStatus, TurnType
from app.prompts import followup, question
from app.repositories.errors import InvalidTransition, SessionNotFound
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


def answer_question(
    repo: SessionRepository,
    llm: BedrockClient,
    user_id: str,
    session_id: str,
    answer: str,
) -> str:
    """Recibe la respuesta del usuario y devuelve la repregunta (RF2.1).

    El estado se comprueba antes de llamar al modelo (RF6.2). Si dos peticiones
    llegan a la vez, ambas pasan esta comprobación, pero solo una confirma la
    transición al guardar; la otra recibe InvalidTransition (RF6.3).
    """
    detail = repo.get_detail(user_id, session_id)
    if detail is None:
        raise SessionNotFound(session_id)
    session = detail.session
    if session.status is not SessionStatus.QUESTION_ASKED:
        raise InvalidTransition(SessionStatus.QUESTION_ASKED.value, session.status.value)
    question_turn = next(t for t in detail.turns if t.type is TurnType.QUESTION)

    config = SessionConfig(
        role=session.role,
        level=session.level,
        interview_type=session.interview_type,
        language=session.language,
    )
    user_prompt = followup.build_user_prompt(config, question_turn.text, answer)
    # Punto de inserción del guardrail de entrada (Task 6): validar `answer`
    # antes de esta llamada.
    response = llm.generate(followup.SYSTEM_PROMPT, user_prompt, max_tokens=300)

    repo.record_followup(
        user_id,
        session_id,
        answer=Turn(type=TurnType.ANSWER, text=answer),
        follow_up=Turn(
            type=TurnType.FOLLOW_UP,
            text=response.text,
            prompt=user_prompt,
            prompt_version=followup.PROMPT_VERSION,
            model_id=response.model_id,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
            latency_ms=response.latency_ms,
        ),
    )
    logger.info(
        "followup_created session_id=%s model=%s latency_ms=%d input_tokens=%d output_tokens=%d",
        session_id,
        response.model_id,
        response.latency_ms,
        response.input_tokens,
        response.output_tokens,
    )
    return response.text
