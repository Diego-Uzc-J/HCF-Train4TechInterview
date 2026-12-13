"""Política de guardrails para una petición: bloqueo, entrada, salida y eventos.

Orden de uso en cada petición (ver design.md):
    ensure_not_blocked()  ->  check_input(respuesta)  ->  modelo  ->  check_output(texto)
Cualquier bloqueo interrumpe la petición antes de guardar nada.
"""
import logging
import re

from app.guardrails.bedrock_guardrail import (
    OUTPUT,
    BedrockGuardrail,
    GuardrailVerdict,
    INPUT,
)
from app.models.security import SecurityEvent
from app.prompts.common import SYSTEM_PROMPT_MARKERS
from app.repositories.security_repo import SecurityRepository
from app.services.bedrock_client import BedrockError

logger = logging.getLogger(__name__)

LEAK_CATEGORY = "SYSTEM_PROMPT_LEAK"


class InputBlocked(Exception):
    """La entrada del usuario fue bloqueada por el guardrail (400)."""

    def __init__(self, categories: tuple[str, ...]):
        super().__init__("Entrada bloqueada por el guardrail")
        self.categories = categories


class OutputBlocked(BedrockError):
    """La salida del modelo fue bloqueada. No es culpa del usuario: 502 genérico."""

    def __init__(self, categories: tuple[str, ...]):
        super().__init__("Salida del modelo bloqueada por el guardrail")
        self.categories = categories


class UserBlocked(Exception):
    """El usuario está bloqueado temporalmente (403)."""

    def __init__(self, retry_after: int):
        super().__init__("Usuario bloqueado temporalmente")
        self.retry_after = retry_after


def _summarize(text: str, limit: int) -> str:
    """Entrada truncada y en una línea para el evento de seguridad (RS3.2)."""
    return re.sub(r"\s+", " ", text).strip()[:limit]


class RequestGuard:
    """Guardrails de una petición, ya asociada al usuario y a su IP."""

    def __init__(
        self,
        user_id: str,
        source_ip: str | None,
        guardrail: BedrockGuardrail,
        security: SecurityRepository,
        summary_chars: int = 200,
    ):
        self._user_id = user_id
        self._source_ip = source_ip
        self._guardrail = guardrail
        self._security = security
        self._summary_chars = summary_chars

    def ensure_not_blocked(self) -> None:
        """RS3.4: un usuario bloqueado recibe 403 sin que se llame a Bedrock."""
        remaining = self._security.blocked_for(self._user_id)
        if remaining > 0:
            raise UserBlocked(remaining)

    def check_input(self, text: str, session_id: str | None = None) -> GuardrailVerdict:
        """Evalúa una respuesta del usuario (RS2.2, RS2.3). Lanza InputBlocked si se bloquea."""
        verdict = self._guardrail.apply(INPUT, text)
        if not verdict.blocked:
            return verdict

        self._security.record_event(
            self._user_id,
            SecurityEvent(
                stage=INPUT,
                categories=list(verdict.categories),
                summary=_summarize(text, self._summary_chars),
                source_ip=self._source_ip,
                session_id=session_id,
                counts_as_attempt=verdict.counts_as_attempt,
            ),
        )
        attempts = None
        if verdict.counts_as_attempt:
            attempts = self._security.record_attempt(self._user_id).attempts
        # Solo categorías y recuentos: nunca el texto del usuario (RN3.2).
        logger.warning(
            "guardrail_blocked stage=INPUT session_id=%s categories=%s counted=%s attempts=%s",
            session_id,
            ",".join(verdict.categories),
            verdict.counts_as_attempt,
            attempts,
        )
        raise InputBlocked(verdict.categories)

    def check_output(self, text: str, session_id: str | None = None) -> GuardrailVerdict:
        """Evalúa un texto generado por el modelo (RS2.4). Lanza OutputBlocked si se bloquea."""
        if any(marker in text for marker in SYSTEM_PROMPT_MARKERS):
            verdict = GuardrailVerdict(OUTPUT, True, (LEAK_CATEGORY,), 0)
        else:
            verdict = self._guardrail.apply(OUTPUT, text)
        if not verdict.blocked:
            return verdict

        # La salida bloqueada no es un intento del usuario: no suma al bloqueo.
        self._security.record_event(
            self._user_id,
            SecurityEvent(
                stage=OUTPUT,
                categories=list(verdict.categories),
                summary=_summarize(text, self._summary_chars),
                source_ip=self._source_ip,
                session_id=session_id,
                counts_as_attempt=False,
            ),
        )
        logger.warning(
            "guardrail_blocked stage=OUTPUT session_id=%s categories=%s",
            session_id,
            ",".join(verdict.categories),
        )
        raise OutputBlocked(verdict.categories)
