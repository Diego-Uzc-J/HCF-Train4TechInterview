"""Eventos de seguridad y bloqueo temporal de usuarios (RS3, RP2).

Ítems bajo la clave del usuario (PK = USER#<id>):
    SEC#<timestamp>#<id corto>  evento de seguridad (con TTL)
    STATE#BLOCK                 intentos recientes y `blocked_until` (epoch, segundos)

El contador de intentos se incrementa con ADD (atómico) y solo cuenta dentro de
una ventana de tiempo: pasada la ventana, el contador empieza de nuevo.
"""
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from botocore.exceptions import ClientError

from app.models.security import BlockState, SecurityEvent
from app.repositories.sessions_repo import _to_item, user_pk

BLOCK_SK = "STATE#BLOCK"


def _conditional_failed(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException"


class SecurityRepository:
    def __init__(
        self,
        table,
        ttl_days: int = 30,
        max_attempts: int = 3,
        block_seconds: int = 3600,
        window_seconds: int = 86400,
        clock: Callable[[], datetime] | None = None,
    ):
        self._table = table
        self._ttl_days = ttl_days
        self._max_attempts = max_attempts
        self._block_seconds = block_seconds
        self._window_seconds = window_seconds
        self._clock = clock or (lambda: datetime.now(UTC))

    # ---------- eventos ----------

    def record_event(self, user_id: str, event: SecurityEvent) -> None:
        now = self._clock()
        stamped = event.model_copy(update={"created_at": now})
        self._table.put_item(
            Item={
                **_to_item(stamped),
                "PK": user_pk(user_id),
                "SK": f"SEC#{now.isoformat()}#{uuid.uuid4().hex[:8]}",
                "item_type": "SEC",
                "ttl": self._ttl(now),
            }
        )

    # ---------- bloqueo ----------

    def record_attempt(self, user_id: str) -> BlockState:
        """Cuenta un intento de inyección y, al llegar al máximo, bloquea al usuario."""
        now = self._clock()
        now_s = int(now.timestamp())
        key = {"PK": user_pk(user_id), "SK": BLOCK_SK}
        common = {":now": now_s, ":iso": now.isoformat(), ":ttl": self._ttl(now), ":one": 1}

        try:
            # Dentro de la ventana (o primer intento): suma 1 de forma atómica.
            response = self._table.update_item(
                Key=key,
                UpdateExpression=(
                    "ADD attempts :one "
                    "SET window_start = if_not_exists(window_start, :now), "
                    "updated_at = :iso, #ttl = :ttl, item_type = :type"
                ),
                ConditionExpression=(
                    "attribute_not_exists(window_start) OR window_start > :cutoff"
                ),
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={
                    **common,
                    ":cutoff": now_s - self._window_seconds,
                    ":type": "STATE",
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if not _conditional_failed(error):
                raise
            # La ventana expiró: el contador empieza de nuevo.
            response = self._table.update_item(
                Key=key,
                UpdateExpression=(
                    "SET attempts = :one, window_start = :now, updated_at = :iso, "
                    "#ttl = :ttl, item_type = :type"
                ),
                ExpressionAttributeNames={"#ttl": "ttl"},
                ExpressionAttributeValues={**common, ":type": "STATE"},
                ReturnValues="ALL_NEW",
            )

        if int(response["Attributes"]["attempts"]) >= self._max_attempts:
            return self._block(key, now_s, now)
        return self._to_state(response["Attributes"])

    def _block(self, key: dict[str, str], now_s: int, now: datetime) -> BlockState:
        try:
            response = self._table.update_item(
                Key=key,
                UpdateExpression=(
                    "SET blocked_until = :until, attempts = :zero, updated_at = :iso "
                    "REMOVE window_start"
                ),
                # Si otra petición ya bloqueó al usuario, no se amplía el bloqueo.
                ConditionExpression="attribute_not_exists(blocked_until) OR blocked_until <= :now",
                ExpressionAttributeValues={
                    ":until": now_s + self._block_seconds,
                    ":zero": 0,
                    ":now": now_s,
                    ":iso": now.isoformat(),
                },
                ReturnValues="ALL_NEW",
            )
            return self._to_state(response["Attributes"])
        except ClientError as error:
            if not _conditional_failed(error):
                raise
            return self.get_state(key["PK"].removeprefix("USER#"))

    def get_state(self, user_id: str) -> BlockState:
        item = self._table.get_item(
            Key={"PK": user_pk(user_id), "SK": BLOCK_SK}, ConsistentRead=True
        ).get("Item")
        return self._to_state(item) if item else BlockState()

    def blocked_for(self, user_id: str) -> int:
        """Segundos que le quedan de bloqueo al usuario (0 si no está bloqueado)."""
        until = self.get_state(user_id).blocked_until
        if until is None:
            return 0
        remaining = int(until.timestamp()) - int(self._clock().timestamp())
        return max(0, remaining)

    # ---------- internos ----------

    @staticmethod
    def _to_state(item: dict[str, Any]) -> BlockState:
        until = item.get("blocked_until")
        return BlockState(
            attempts=int(item.get("attempts", 0)),
            blocked_until=datetime.fromtimestamp(int(until), UTC) if until else None,
        )

    def _ttl(self, now: datetime) -> int:
        return int(now.timestamp()) + self._ttl_days * 86400
