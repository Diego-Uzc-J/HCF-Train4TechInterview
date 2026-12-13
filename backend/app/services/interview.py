"""Lógica de negocio de la entrevista."""
import logging
from dataclasses import dataclass

from app.config import Settings
from app.models.domain import Evaluation, Session, SessionConfig, SessionDetail, Turn
from app.models.enums import SessionStatus, TurnType
from app.prompts import evaluation as evaluation_prompt
from app.prompts import followup, question
from app.repositories.errors import InvalidTransition, SessionNotFound
from app.repositories.sessions_repo import SessionRepository
from app.services.bedrock_client import BedrockClient, BedrockError, ModelResponse
from app.services.evaluation import generate_evaluation
from app.services.text import strip_wrapping_quotes

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class FollowUpResult:
    """Resultado de responder la repregunta: la pregunta siguiente o la evaluación final."""

    status: SessionStatus
    question: str | None = None
    question_number: int | None = None
    total_questions: int | None = None
    evaluation: Evaluation | None = None


def _load_active(
    repo: SessionRepository, user_id: str, session_id: str, expected: SessionStatus
) -> SessionDetail:
    """Carga la sesión y comprueba dueño y estado antes de llamar al modelo (RF6.5)."""
    detail = repo.get_detail(user_id, session_id)
    if detail is None:
        raise SessionNotFound(session_id)
    if detail.session.status is not expected:
        raise InvalidTransition(expected.value, detail.session.status.value)
    return detail


def _config_of(session: Session) -> SessionConfig:
    return SessionConfig(
        role=session.role,
        level=session.level,
        interview_type=session.interview_type,
        language=session.language,
        num_questions=session.num_questions,
    )


def _clean(response: ModelResponse) -> str:
    """Texto del modelo sin comillas envolventes. Si queda vacío, es un fallo del modelo."""
    text = strip_wrapping_quotes(response.text)
    if not text:
        raise BedrockError("El modelo devolvió una respuesta vacía")
    return text


def _model_turn(
    turn_type: TurnType, text: str, prompt: str, prompt_version: str, response: ModelResponse
) -> Turn:
    return Turn(
        type=turn_type,
        text=text,
        prompt=prompt,
        prompt_version=prompt_version,
        model_id=response.model_id,
        input_tokens=response.input_tokens,
        output_tokens=response.output_tokens,
        latency_ms=response.latency_ms,
    )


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
    text = _clean(response)

    turn = _model_turn(
        TurnType.QUESTION, text, user_prompt, question.PROMPT_VERSION, response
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
    return session, text


def answer_question(
    repo: SessionRepository,
    llm: BedrockClient,
    user_id: str,
    session_id: str,
    answer: str,
) -> str:
    """Recibe la respuesta a la pregunta de la ronda actual y devuelve la repregunta (RF2.1).

    El estado se comprueba antes de llamar al modelo (RF6.5). Si dos peticiones
    llegan a la vez, ambas pasan esta comprobación, pero solo una confirma la
    transición al guardar; la otra recibe InvalidTransition (RF6.6).
    """
    detail = _load_active(repo, user_id, session_id, SessionStatus.QUESTION_ASKED)
    session = detail.session
    round_ = session.current_question
    question_turn = next(
        t for t in detail.turns if t.type is TurnType.QUESTION and t.question_index == round_
    )

    user_prompt = followup.build_user_prompt(_config_of(session), question_turn.text, answer)
    # Punto de inserción del guardrail de entrada (Task 6): validar `answer`
    # antes de esta llamada.
    response = llm.generate(followup.SYSTEM_PROMPT, user_prompt, max_tokens=300)
    text = _clean(response)

    repo.record_followup(
        user_id,
        session_id,
        answer=Turn(type=TurnType.ANSWER, text=answer),
        follow_up=_model_turn(
            TurnType.FOLLOW_UP, text, user_prompt, followup.PROMPT_VERSION, response
        ),
        question_index=round_,
    )
    _log_model_call("followup_created", session_id, round_, response)
    return text


def answer_followup(
    repo: SessionRepository,
    llm: BedrockClient,
    evaluation_llm: BedrockClient,
    settings: Settings,
    user_id: str,
    session_id: str,
    answer: str,
) -> FollowUpResult:
    """Recibe la respuesta a la repregunta (RF2.2, RF2.3).

    En una ronda intermedia genera la pregunta siguiente. En la última ronda
    genera la evaluación y completa la sesión.
    """
    detail = _load_active(repo, user_id, session_id, SessionStatus.FOLLOWUP_ASKED)
    session = detail.session
    round_ = session.current_question
    total = session.num_questions

    if round_ >= total:
        return _complete(repo, evaluation_llm, settings, detail, user_id, answer)

    previous = [t.text for t in detail.turns if t.type is TurnType.QUESTION]
    user_prompt = question.build_next_question_prompt(
        _config_of(session), previous, question_number=round_ + 1, total_questions=total
    )
    # Punto de inserción del guardrail de entrada (Task 6): validar `answer`
    # antes de esta llamada.
    response = llm.generate(question.NEXT_SYSTEM_PROMPT, user_prompt)
    text = _clean(response)

    repo.advance_to_next_question(
        user_id,
        session_id,
        followup_answer=Turn(type=TurnType.FOLLOWUP_ANSWER, text=answer),
        next_question=_model_turn(
            TurnType.QUESTION, text, user_prompt, question.NEXT_PROMPT_VERSION, response
        ),
        question_index=round_,
    )
    _log_model_call("next_question_created", session_id, round_ + 1, response)
    return FollowUpResult(
        status=SessionStatus.QUESTION_ASKED,
        question=text,
        question_number=round_ + 1,
        total_questions=total,
    )


def _complete(
    repo: SessionRepository,
    evaluation_llm: BedrockClient,
    settings: Settings,
    detail: SessionDetail,
    user_id: str,
    answer: str,
) -> FollowUpResult:
    """Última ronda: evalúa la entrevista completa y cierra la sesión (RF2.3, RF3)."""
    session = detail.session
    round_ = session.current_question
    final_answer = Turn(type=TurnType.FOLLOWUP_ANSWER, text=answer)

    transcript = evaluation_prompt.build_transcript(
        [*detail.turns, final_answer.model_copy(update={"question_index": round_})],
        settings.max_transcript_chars,
    )
    user_prompt = evaluation_prompt.build_user_prompt(
        _config_of(session), transcript, session.num_questions
    )
    # Punto de inserción del guardrail de entrada (Task 6): validar `answer`
    # antes de esta llamada.
    generated = generate_evaluation(evaluation_llm, evaluation_prompt.SYSTEM_PROMPT, user_prompt)

    repo.complete_session(
        user_id,
        session.session_id,
        final_answer,
        generated.evaluation,
        question_index=round_,
        metadata=generated.metadata,
    )
    meta = generated.metadata
    logger.info(
        "evaluation_created session_id=%s model=%s attempts=%d latency_ms=%d "
        "input_tokens=%d output_tokens=%d",
        session.session_id,
        meta.model_id,
        meta.attempts,
        meta.latency_ms,
        meta.input_tokens,
        meta.output_tokens,
    )
    return FollowUpResult(status=SessionStatus.COMPLETED, evaluation=generated.evaluation)


def _log_model_call(event: str, session_id: str, round_: int, response: ModelResponse) -> None:
    # Sin contenido de prompts ni respuestas (RN3.2).
    logger.info(
        "%s session_id=%s round=%d model=%s latency_ms=%d input_tokens=%d output_tokens=%d",
        event,
        session_id,
        round_,
        response.model_id,
        response.latency_ms,
        response.input_tokens,
        response.output_tokens,
    )
