"""Generación y validación de la evaluación final (RF3)."""
import json
import logging
import re
from dataclasses import dataclass

from pydantic import ValidationError

from app.models.domain import Evaluation, EvaluationMetadata
from app.prompts import evaluation as evaluation_prompt
from app.services.bedrock_client import BedrockClient, BedrockError

logger = logging.getLogger(__name__)

EVAL_MAX_TOKENS = 1000
EVAL_TEMPERATURE = 0.2
# Reintento por salida inválida solo si el primer intento fue rápido: el segundo
# puede tardar hasta el read_timeout de la evaluación (15 s) y todo debe caber
# en los 29 s de API Gateway.
RETRY_MAX_FIRST_LATENCY_MS = 10_000
MAX_ATTEMPTS = 2

_FENCE_RE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


class EvaluationError(BedrockError):
    """El modelo no devolvió una evaluación válida (se traduce a 502)."""


class EvaluationParseError(ValueError):
    """Salida del modelo que no se puede convertir en una Evaluation."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def _json_candidates(text: str):
    """Objetos JSON que aparecen en el texto, en orden.

    Acepta el JSON solo, dentro de un bloque ``` o rodeado de texto.
    """
    stripped = _FENCE_RE.sub("", text.strip()).strip()
    decoder = json.JSONDecoder()
    position = stripped.find("{")
    while position != -1:
        try:
            value, end = decoder.raw_decode(stripped, position)
        except json.JSONDecodeError:
            position = stripped.find("{", position + 1)
            continue
        yield value
        position = stripped.find("{", end)


def parse_evaluation(text: str) -> Evaluation:
    """Extrae y valida la evaluación. `puntaje_global` del modelo se ignora."""
    reason = "sin_json"
    for candidate in _json_candidates(text):
        if not isinstance(candidate, dict):
            reason = "json_no_es_objeto"
            continue
        try:
            return Evaluation.model_validate(candidate)
        except ValidationError as error:
            fields = sorted({str(e["loc"][0]) for e in error.errors() if e["loc"]})
            reason = "esquema_invalido:" + ",".join(fields)
    raise EvaluationParseError(reason)


@dataclass(frozen=True)
class GeneratedEvaluation:
    evaluation: Evaluation
    metadata: EvaluationMetadata


def generate_evaluation(llm: BedrockClient, system: str, user: str) -> GeneratedEvaluation:
    """Pide la evaluación al modelo y la valida; reintenta una vez si es inválida (RF3.5, RF3.6)."""
    input_tokens = output_tokens = latency_ms = 0
    model_id = llm.model_id

    for attempt in range(1, MAX_ATTEMPTS + 1):
        response = llm.generate(
            system, user, max_tokens=EVAL_MAX_TOKENS, temperature=EVAL_TEMPERATURE
        )
        model_id = response.model_id
        input_tokens += response.input_tokens
        output_tokens += response.output_tokens
        latency_ms += response.latency_ms
        try:
            evaluation = parse_evaluation(response.text)
        except EvaluationParseError as error:
            # Solo el motivo, nunca el texto del modelo (RN3.2).
            logger.warning("evaluation_invalid attempt=%d reason=%s", attempt, error.reason)
            if attempt == MAX_ATTEMPTS or response.latency_ms > RETRY_MAX_FIRST_LATENCY_MS:
                break
            continue
        return GeneratedEvaluation(
            evaluation=evaluation,
            metadata=EvaluationMetadata(
                model_id=model_id,
                prompt_version=evaluation_prompt.PROMPT_VERSION,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                attempts=attempt,
            ),
        )

    logger.error("evaluation_failed model=%s", model_id)
    raise EvaluationError("El modelo no devolvió una evaluación válida")
