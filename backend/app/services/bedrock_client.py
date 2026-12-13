"""Cliente de Amazon Bedrock (Converse API)."""
import logging
import time
from dataclasses import dataclass
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.config import get_settings

logger = logging.getLogger(__name__)


class BedrockError(Exception):
    """Fallo al invocar el modelo o respuesta inutilizable (se traduce a 502)."""


@dataclass(frozen=True)
class ModelResponse:
    text: str
    model_id: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    stop_reason: str | None = None


class BedrockClient:
    def __init__(self, client, model_id: str):
        self._client = client
        self.model_id = model_id

    def generate(
        self,
        system: str,
        user: str,
        max_tokens: int = 400,
        temperature: float = 0.7,
    ) -> ModelResponse:
        started = time.perf_counter()
        try:
            response = self._client.converse(
                modelId=self.model_id,
                system=[{"text": system}],
                messages=[{"role": "user", "content": [{"text": user}]}],
                inferenceConfig={
                    "maxTokens": max_tokens,
                    "temperature": temperature,
                    "topP": 0.9,
                },
            )
        except (ClientError, BotoCoreError) as error:
            # No se registra el prompt ni la respuesta (RN3), solo el tipo de error.
            logger.error("bedrock_error type=%s model=%s", type(error).__name__, self.model_id)
            raise BedrockError("Fallo al invocar el modelo") from error
        latency_ms = int((time.perf_counter() - started) * 1000)

        try:
            blocks = response["output"]["message"]["content"]
            text = "".join(b.get("text", "") for b in blocks).strip()
            usage = response.get("usage", {})
        except (KeyError, TypeError) as error:
            raise BedrockError("Respuesta del modelo con formato inesperado") from error
        if not text:
            raise BedrockError("El modelo devolvió una respuesta vacía")

        return ModelResponse(
            text=text,
            model_id=self.model_id,
            input_tokens=int(usage.get("inputTokens", 0)),
            output_tokens=int(usage.get("outputTokens", 0)),
            latency_ms=latency_ms,
            stop_reason=response.get("stopReason"),
        )


@lru_cache
def get_bedrock_client() -> BedrockClient:
    """Cliente reutilizable entre invocaciones.

    Los timeouts dejan margen dentro de los 29 s de API Gateway: 2 intentos de
    12 s como máximo. Se usa `total_max_attempts` porque `max_attempts` de botocore
    cuenta solo los reintentos, sin el primer intento.
    """
    config = Config(
        connect_timeout=3,
        read_timeout=12,
        retries={"total_max_attempts": 2, "mode": "standard"},
    )
    client = boto3.client("bedrock-runtime", config=config)
    return BedrockClient(client, get_settings().bedrock_model_id)


@lru_cache
def get_evaluation_client() -> BedrockClient:
    """Cliente para la evaluación: más tiempo de lectura y sin reintentos de botocore.

    La salida es más larga (hasta ~1000 tokens) y la entrada puede ser de miles de
    tokens. Con 15 s de lectura y un solo intento (`total_max_attempts: 1`), más un
    posible reintento por salida inválida (ver services/evaluation.py), el total
    cabe en los 29 s de API Gateway.
    """
    config = Config(
        connect_timeout=3,
        read_timeout=15,
        retries={"total_max_attempts": 1, "mode": "standard"},
    )
    client = boto3.client("bedrock-runtime", config=config)
    return BedrockClient(client, get_settings().bedrock_model_id)
