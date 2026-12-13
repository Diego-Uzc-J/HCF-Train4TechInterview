"""Repositorio de sesiones, turnos y evaluaciones (tabla única).

Claves (ver design.md):
    PK = USER#<user_id>
    SK = SESSION#<sid>#META | SESSION#<sid>#TURN#<nn> | SESSION#<sid>#EVAL

El número de turno es (ronda - 1) * 4 + paso (ver models/enums.py), hasta 20 turnos.
Los ítems META llevan además gsi1pk/gsi1sk para listar el historial por fecha.
Toda lectura y escritura usa el PK del usuario, así que una sesión ajena
se comporta como inexistente.
"""
import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError
from pydantic import BaseModel

from app.models.domain import (
    Evaluation,
    EvaluationMetadata,
    Session,
    SessionConfig,
    SessionDetail,
    Turn,
)
from app.models.enums import MAX_QUESTIONS, SessionStatus, TurnType, turn_number
from app.repositories.errors import InvalidTransition, RepositoryError, SessionNotFound

GSI_NAME = "GSI1"
DEFAULT_LIST_LIMIT = 50


def user_pk(user_id: str) -> str:
    return f"USER#{user_id}"


def meta_sk(session_id: str) -> str:
    return f"SESSION#{session_id}#META"


def turn_sk(session_id: str, question_index: int, turn_type: TurnType) -> str:
    return f"SESSION#{session_id}#TURN#{turn_number(question_index, turn_type):02d}"


def eval_sk(session_id: str) -> str:
    return f"SESSION#{session_id}#EVAL"


def _to_item(model: BaseModel) -> dict[str, Any]:
    """Convierte un modelo a un dict apto para DynamoDB (sin floats, sin None)."""
    return json.loads(model.model_dump_json(exclude_none=True), parse_float=Decimal)


def _is_cancelled(error: ClientError) -> bool:
    return error.response.get("Error", {}).get("Code") == "TransactionCanceledException"


class SessionRepository:
    def __init__(
        self,
        table,
        ttl_days: int = 30,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], str] | None = None,
    ):
        self._table = table
        self._table_name = table.name
        self._client = table.meta.client
        self._ttl_days = ttl_days
        self._clock = clock or (lambda: datetime.now(UTC))
        self._new_id = id_factory or (lambda: uuid.uuid4().hex)

    # ---------- escritura ----------

    def create_session(
        self,
        user_id: str,
        config: SessionConfig,
        question: Turn,
        source_ip: str | None = None,
        user_agent: str | None = None,
    ) -> Session:
        """Crea la sesión en QUESTION_ASKED junto con el turno de la pregunta (atómico)."""
        if question.type is not TurnType.QUESTION:
            raise ValueError("El primer turno debe ser de tipo QUESTION")
        now = self._clock()
        session = Session(
            session_id=self._new_id(),
            user_id=user_id,
            status=SessionStatus.QUESTION_ASKED,
            source_ip=source_ip,
            user_agent=user_agent,
            created_at=now,
            updated_at=now,
            **config.model_dump(),
        )
        meta = {
            **_to_item(session),
            "PK": user_pk(user_id),
            "SK": meta_sk(session.session_id),
            "item_type": "META",
            "gsi1pk": user_pk(user_id),
            "gsi1sk": f"{now.isoformat()}#{session.session_id}",
            "ttl": self._ttl(now),
        }
        self._client.transact_write_items(
            TransactItems=[
                self._put(meta),
                self._put(self._turn_item(user_id, session.session_id, question, 1, now)),
            ]
        )
        return session

    def record_followup(
        self,
        user_id: str,
        session_id: str,
        answer: Turn,
        follow_up: Turn,
        *,
        question_index: int,
    ) -> Session:
        """QUESTION_ASKED -> FOLLOWUP_ASKED en la ronda `question_index`.

        Guarda la respuesta y la repregunta de esa ronda.
        """
        self._require_type(answer, TurnType.ANSWER)
        self._require_type(follow_up, TurnType.FOLLOW_UP)
        return self._advance(
            user_id,
            session_id,
            expected=SessionStatus.QUESTION_ASKED,
            new_status=SessionStatus.FOLLOWUP_ASKED,
            question_index=question_index,
            turns=[(answer, question_index), (follow_up, question_index)],
        )

    def advance_to_next_question(
        self,
        user_id: str,
        session_id: str,
        followup_answer: Turn,
        next_question: Turn,
        *,
        question_index: int,
    ) -> Session:
        """FOLLOWUP_ASKED -> QUESTION_ASKED, pasando de la ronda k a la k + 1.

        Solo vale en rondas intermedias (`question_index < num_questions`).
        Guarda la respuesta a la repregunta (ronda k) y la nueva pregunta (ronda k + 1).
        """
        self._require_type(followup_answer, TurnType.FOLLOWUP_ANSWER)
        self._require_type(next_question, TurnType.QUESTION)
        return self._advance(
            user_id,
            session_id,
            expected=SessionStatus.FOLLOWUP_ASKED,
            new_status=SessionStatus.QUESTION_ASKED,
            question_index=question_index,
            turns=[(followup_answer, question_index), (next_question, question_index + 1)],
            next_round=True,
        )

    def complete_session(
        self,
        user_id: str,
        session_id: str,
        final_answer: Turn,
        evaluation: Evaluation,
        *,
        question_index: int,
        metadata: EvaluationMetadata | None = None,
    ) -> Session:
        """FOLLOWUP_ASKED -> COMPLETED en la última ronda.

        Solo vale si `question_index == num_questions`. Guarda la respuesta a la
        repregunta y la evaluación, con los metadatos de su generación (RP1.3).
        """
        self._require_type(final_answer, TurnType.FOLLOWUP_ANSWER)
        return self._advance(
            user_id,
            session_id,
            expected=SessionStatus.FOLLOWUP_ASKED,
            new_status=SessionStatus.COMPLETED,
            question_index=question_index,
            turns=[(final_answer, question_index)],
            evaluation=evaluation,
            metadata=metadata,
            last_round=True,
        )

    # ---------- lectura ----------

    def get_session(self, user_id: str, session_id: str) -> Session | None:
        response = self._table.get_item(
            Key={"PK": user_pk(user_id), "SK": meta_sk(session_id)},
            ConsistentRead=True,
        )
        item = response.get("Item")
        return Session(**item) if item else None

    def get_detail(self, user_id: str, session_id: str) -> SessionDetail | None:
        items = self._query_all(
            KeyConditionExpression=Key("PK").eq(user_pk(user_id))
            & Key("SK").begins_with(f"SESSION#{session_id}#"),
            ConsistentRead=True,
        )
        meta = next((i for i in items if i["item_type"] == "META"), None)
        if meta is None:
            return None
        turns = sorted(
            (i for i in items if i["item_type"] == "TURN"), key=lambda i: i["SK"]
        )
        evaluation = next((i for i in items if i["item_type"] == "EVAL"), None)
        return SessionDetail(
            session=Session(**meta),
            turns=[Turn(**t) for t in turns],
            evaluation=Evaluation(**evaluation) if evaluation else None,
        )

    def list_sessions(self, user_id: str, limit: int = DEFAULT_LIST_LIMIT) -> list[Session]:
        """Sesiones del usuario, de la más reciente a la más antigua (RF5.1)."""
        response = self._table.query(
            IndexName=GSI_NAME,
            KeyConditionExpression=Key("gsi1pk").eq(user_pk(user_id)),
            ScanIndexForward=False,
            Limit=limit,
        )
        return [Session(**item) for item in response["Items"]]

    # ---------- internos ----------

    def _advance(
        self,
        user_id: str,
        session_id: str,
        *,
        expected: SessionStatus,
        new_status: SessionStatus,
        question_index: int,
        turns: list[tuple[Turn, int]],
        evaluation: Evaluation | None = None,
        metadata: EvaluationMetadata | None = None,
        next_round: bool = False,
        last_round: bool = False,
    ) -> Session:
        """Aplica una transición de forma atómica.

        La condición exige el estado esperado y la ronda actual. Si `next_round`,
        además debe quedar una ronda después; si `last_round`, debe ser la última.
        """
        if not 1 <= question_index <= MAX_QUESTIONS:
            raise ValueError(f"question_index fuera de rango: {question_index}")
        now = self._clock()

        condition = "attribute_exists(PK) AND #st = :expected AND current_question = :q"
        update = "SET #st = :new, updated_at = :now"
        values: dict[str, Any] = {
            ":new": new_status.value,
            ":expected": expected.value,
            ":q": question_index,
            ":now": now.isoformat(),
        }
        if next_round:
            condition += " AND num_questions > :q"
            update += ", current_question = :next"
            values[":next"] = question_index + 1
        if last_round:
            condition += " AND num_questions = :q"

        items: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": self._table_name,
                    "Key": {"PK": user_pk(user_id), "SK": meta_sk(session_id)},
                    "UpdateExpression": update,
                    "ConditionExpression": condition,
                    "ExpressionAttributeNames": {"#st": "status"},
                    "ExpressionAttributeValues": values,
                }
            }
        ]
        items += [
            self._put(self._turn_item(user_id, session_id, turn, index, now))
            for turn, index in turns
        ]
        if evaluation is not None:
            items.append(
                self._put(self._eval_item(user_id, session_id, evaluation, metadata, now))
            )

        try:
            self._client.transact_write_items(TransactItems=items)
        except ClientError as error:
            if not _is_cancelled(error):
                raise
            raise self._explain_conflict(
                user_id, session_id, expected, question_index, next_round, last_round
            ) from error
        updated = self.get_session(user_id, session_id)
        assert updated is not None
        return updated

    def _explain_conflict(
        self,
        user_id: str,
        session_id: str,
        expected: SessionStatus,
        question_index: int,
        next_round: bool,
        last_round: bool,
    ) -> Exception:
        """Traduce una transacción cancelada al error de dominio que corresponde."""
        current = self.get_session(user_id, session_id)
        if current is None:
            return SessionNotFound(session_id)
        if current.status is not expected:
            return InvalidTransition(expected.value, current.status.value)
        if current.current_question != question_index:
            return InvalidTransition(
                f"{expected.value} (ronda {question_index})",
                f"{current.status.value} (ronda {current.current_question})",
            )
        if next_round and question_index >= current.num_questions:
            return InvalidTransition("ronda intermedia", "última ronda")
        if last_round and question_index != current.num_questions:
            return InvalidTransition("última ronda", "ronda intermedia")
        return RepositoryError(f"Transacción cancelada sin causa de dominio: {session_id}")

    def _put(self, item: dict[str, Any]) -> dict[str, Any]:
        return {
            "Put": {
                "TableName": self._table_name,
                "Item": item,
                "ConditionExpression": "attribute_not_exists(PK)",
            }
        }

    def _turn_item(
        self, user_id: str, session_id: str, turn: Turn, question_index: int, now: datetime
    ) -> dict[str, Any]:
        stamped = turn.model_copy(update={"created_at": now, "question_index": question_index})
        return {
            **_to_item(stamped),
            "PK": user_pk(user_id),
            "SK": turn_sk(session_id, question_index, turn.type),
            "item_type": "TURN",
            "ttl": self._ttl(now),
        }

    def _eval_item(
        self,
        user_id: str,
        session_id: str,
        evaluation: Evaluation,
        metadata: EvaluationMetadata | None,
        now: datetime,
    ) -> dict[str, Any]:
        return {
            **_to_item(evaluation),
            **(_to_item(metadata) if metadata else {}),
            "PK": user_pk(user_id),
            "SK": eval_sk(session_id),
            "item_type": "EVAL",
            "created_at": now.isoformat(),
            "ttl": self._ttl(now),
        }

    def _ttl(self, now: datetime) -> int:
        return int(now.timestamp()) + self._ttl_days * 86400

    def _query_all(self, **kwargs: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        while True:
            response = self._table.query(**kwargs)
            items += response["Items"]
            if "LastEvaluatedKey" not in response:
                return items
            kwargs["ExclusiveStartKey"] = response["LastEvaluatedKey"]

    @staticmethod
    def _require_type(turn: Turn, expected: TurnType) -> None:
        if turn.type is not expected:
            raise ValueError(f"Se esperaba un turno {expected.value}, llegó {turn.type.value}")
