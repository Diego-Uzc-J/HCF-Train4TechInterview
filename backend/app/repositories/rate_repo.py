"""Límites de uso por usuario y por hora (RS4).

Un ítem por usuario y hora (PK = USER#<id>, SK = RATE#<yyyymmddhh> en UTC) con un
contador por tipo de recurso. El contador sube con ADD y una condición, así el
límite se cumple aunque lleguen peticiones simultáneas. Es una ventana fija por hora
natural: en el cambio de hora un usuario puede encadenar el máximo de dos horas.
"""
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from botocore.exceptions import ClientError

from app.repositories.sessions_repo import user_pk

SESSIONS = "sessions"
MODEL_CALLS = "model_calls"
KINDS = (SESSIONS, MODEL_CALLS)


class RateLimitExceeded(Exception):
    """El usuario superó un límite horario (429)."""

    def __init__(self, kind: str, retry_after: int):
        super().__init__(f"Límite horario superado: {kind}")
        self.kind = kind
        self.retry_after = retry_after


def rate_sk(now: datetime) -> str:
    return f"RATE#{now.strftime('%Y%m%d%H')}"


class RateLimiter:
    def __init__(
        self,
        table,
        max_sessions: int = 10,
        max_model_calls: int = 60,
        clock: Callable[[], datetime] | None = None,
    ):
        self._table = table
        self._limits = {SESSIONS: max_sessions, MODEL_CALLS: max_model_calls}
        self._clock = clock or (lambda: datetime.now(UTC))

    def consume(self, user_id: str, kind: str) -> int:
        """Cuenta un uso de `kind`. Lanza RateLimitExceeded si ya se alcanzó el límite.

        Devuelve el uso acumulado en la hora actual, incluido este.
        """
        if kind not in KINDS:
            raise ValueError(f"Tipo de límite desconocido: {kind}")
        now = self._clock()
        try:
            response = self._table.update_item(
                Key={"PK": user_pk(user_id), "SK": rate_sk(now)},
                UpdateExpression=(
                    "ADD #count :one SET #ttl = :ttl, updated_at = :iso, item_type = :type"
                ),
                ConditionExpression="attribute_not_exists(#count) OR #count < :max",
                ExpressionAttributeNames={"#count": kind, "#ttl": "ttl"},
                ExpressionAttributeValues={
                    ":one": 1,
                    ":max": self._limits[kind],
                    # El ítem solo importa durante su hora; se conserva un poco más.
                    ":ttl": int((now + timedelta(hours=2)).timestamp()),
                    ":iso": now.isoformat(),
                    ":type": "RATE",
                },
                ReturnValues="UPDATED_NEW",
            )
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            raise RateLimitExceeded(kind, self.seconds_to_next_hour(now)) from error
        return int(response["Attributes"][kind])

    @staticmethod
    def seconds_to_next_hour(now: datetime) -> int:
        next_hour = now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return max(1, int((next_hour - now).total_seconds()))
