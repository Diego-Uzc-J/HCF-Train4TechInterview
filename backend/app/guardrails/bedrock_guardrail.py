"""Cliente de Amazon Bedrock Guardrails (ApplyGuardrail)."""
import logging
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_settings
from app.services.bedrock_client import BedrockError

logger = logging.getLogger(__name__)

INPUT = "INPUT"
OUTPUT = "OUTPUT"

# Categorías que cuentan como intento de inyección (RS3.3): el filtro de prompt
# attack y cualquier tema denegado. Los filtros de contenido (insultos, odio...)
# bloquean la petición pero no cuentan para el bloqueo del usuario.
PROMPT_ATTACK = "PROMPT_ATTACK"
TOPIC_PREFIX = "TOPIC:"
CONTENT_PREFIX = "CONTENT:"


class GuardrailError(BedrockError):
    """No se pudo evaluar el texto. La aplicación falla cerrado (502)."""


@dataclass(frozen=True)
class GuardrailVerdict:
    source: str
    blocked: bool
    categories: tuple[str, ...] = ()
    latency_ms: int = 0

    @property
    def counts_as_attempt(self) -> bool:
        return self.blocked and any(
            c == PROMPT_ATTACK or c.startswith(TOPIC_PREFIX) for c in self.categories
        )

    def as_record(self) -> dict[str, Any]:
        """Resultado que se guarda en el turno (`guardrail_result`, RP1.2)."""
        return {
            "source": self.source,
            "action": "GUARDRAIL_INTERVENED" if self.blocked else "NONE",
            "categories": list(self.categories),
            "latency_ms": self.latency_ms,
        }


def _blocked_categories(assessments: list[dict[str, Any]]) -> tuple[str, ...]:
    """Categorías que bloquearon el texto, a partir de las evaluaciones del guardrail."""
    found: list[str] = []
    for assessment in assessments:
        for item in assessment.get("contentPolicy", {}).get("filters", []):
            if item.get("action") == "BLOCKED":
                kind = item.get("type", "UNKNOWN")
                found.append(PROMPT_ATTACK if kind == PROMPT_ATTACK else f"{CONTENT_PREFIX}{kind}")
        for item in assessment.get("topicPolicy", {}).get("topics", []):
            if item.get("action") == "BLOCKED":
                found.append(f"{TOPIC_PREFIX}{item.get('name', 'UNKNOWN')}")
        for item in assessment.get("wordPolicy", {}).get("customWords", []):
            if item.get("action") == "BLOCKED":
                found.append("WORD")
        for item in assessment.get("sensitiveInformationPolicy", {}).get("piiEntities", []):
            if item.get("action") == "BLOCKED":
                found.append("PII")
    return tuple(dict.fromkeys(found))  # sin repetidos, conservando el orden


class BedrockGuardrail:
    def __init__(self, client, guardrail_id: str, version: str = "DRAFT"):
        self._client = client
        self._guardrail_id = guardrail_id
        self._version = version

    def apply(self, source: str, text: str) -> GuardrailVerdict:
        """Evalúa `text` como entrada del usuario (INPUT) o salida del modelo (OUTPUT)."""
        if not self._guardrail_id:
            logger.error("guardrail_not_configured")
            raise GuardrailError("El guardrail no está configurado")
        started = time.perf_counter()
        try:
            response = self._client.apply_guardrail(
                guardrailIdentifier=self._guardrail_id,
                guardrailVersion=self._version,
                source=source,
                content=[{"text": {"text": text}}],
                outputScope="INTERVENTIONS",
            )
        except (ClientError, BotoCoreError) as error:
            # Solo el tipo de error: nunca el texto evaluado (RN3.2).
            logger.error("guardrail_error type=%s source=%s", type(error).__name__, source)
            raise GuardrailError("Fallo al evaluar el texto con el guardrail") from error
        latency_ms = int((time.perf_counter() - started) * 1000)

        action = response.get("action")
        if action not in ("NONE", "GUARDRAIL_INTERVENED"):
            raise GuardrailError("Respuesta del guardrail con formato inesperado")
        if action == "NONE":
            return GuardrailVerdict(source, False, (), latency_ms)

        categories = _blocked_categories(response.get("assessments", []))
        # Intervino sin una categoría reconocible (por ejemplo, un enmascarado): se
        # bloquea igualmente, porque el guardrail decidió intervenir.
        return GuardrailVerdict(source, True, categories or ("UNSPECIFIED",), latency_ms)


@lru_cache
def get_bedrock_guardrail() -> BedrockGuardrail:
    """Cliente reutilizable. Si falta GUARDRAIL_ID no falla al crearse, sino al usarse
    (`apply` lanza GuardrailError): así las lecturas siguen funcionando y las
    escrituras fallan cerradas."""
    settings = get_settings()
    config = Config(
        connect_timeout=3,
        read_timeout=6,
        retries={"total_max_attempts": 2, "mode": "standard"},
    )
    client = boto3.client("bedrock-runtime", config=config)
    return BedrockGuardrail(client, settings.guardrail_id, settings.guardrail_version)
