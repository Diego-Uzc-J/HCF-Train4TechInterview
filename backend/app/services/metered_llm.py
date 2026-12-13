"""Cliente de modelo que cuenta cada llamada contra el límite horario del usuario."""
import logging
from typing import Any

from app.repositories.rate_repo import MODEL_CALLS, RateLimiter
from app.services.bedrock_client import ModelResponse


logger = logging.getLogger(__name__)


class MeteredLLM:
    """Envuelve un cliente de Bedrock. Cuenta *antes* de llamar al modelo.

    Si el límite está agotado, lanza RateLimitExceeded y el modelo no se llama.
    Cada llamada real cuenta, también el reintento de una evaluación inválida y las
    llamadas que luego fallan: así el gasto está acotado aunque el usuario fuerce errores.
    """

    def __init__(self, inner, limiter: RateLimiter, user_id: str):
        self._inner = inner
        self._limiter = limiter
        self._user_id = user_id

    @property
    def model_id(self) -> str:
        return self._inner.model_id

    def generate(self, system: str, user: str, **kwargs: Any) -> ModelResponse:
        self._limiter.consume(self._user_id, MODEL_CALLS)
        # Una línea por llamada real al modelo: base de la métrica de gasto (ver template.yaml).
        logger.info("model_call model=%s", self._inner.model_id)
        return self._inner.generate(system, user, **kwargs)
