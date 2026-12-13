"""Demo de la Task 2: crea una sesión en la tabla DynamoDB real, la lee y la borra.

Uso:
    TABLE_NAME=interview-copilot-table AWS_REGION=us-east-2 \\
        .venv/bin/python scripts/demo_task2.py [--keep]
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import boto3  # noqa: E402

from app.models.domain import Evaluation, SessionConfig, Turn  # noqa: E402
from app.models.enums import TurnType  # noqa: E402
from app.repositories.sessions_repo import SessionRepository, user_pk  # noqa: E402

USER = "demo-task2-user"


def main(keep: bool) -> None:
    table_name = os.environ["TABLE_NAME"]
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION", "us-east-2")
    table = boto3.resource("dynamodb", region_name=region).Table(table_name)
    repo = SessionRepository(table, ttl_days=1)

    config = SessionConfig(role="Backend", level="Senior", interview_type="coding")
    session = repo.create_session(
        USER,
        config,
        Turn(type=TurnType.QUESTION, text="Implementa un LRU cache.", model_id="demo"),
        source_ip="203.0.113.7",
        user_agent="demo-task2",
    )
    print(f"Sesión creada: {session.session_id} ({session.status})")

    repo.record_followup(
        USER,
        session.session_id,
        Turn(type=TurnType.ANSWER, text="Usaría un dict y una lista doblemente enlazada."),
        Turn(type=TurnType.FOLLOW_UP, text="¿Y si necesitas thread-safety?"),
        question_index=1,
    )
    c = {"score": 8, "feedback": "Bien."}
    repo.complete_session(
        USER,
        session.session_id,
        Turn(type=TurnType.FOLLOWUP_ANSWER, text="Un lock por operación."),
        Evaluation(claridad=c, complejidad=c, casos_borde=c, comunicacion=c, resumen="Sólido."),
        question_index=1,
    )

    detail = repo.get_detail(USER, session.session_id)
    print(f"Estado: {detail.session.status} | turnos: {[t.type.value for t in detail.turns]}")
    print(f"Evaluación: puntaje_global={detail.evaluation.puntaje_global}")
    print(f"Historial del usuario: {[s.session_id for s in repo.list_sessions(USER)]}")

    if keep:
        print("Ítems conservados (expiran por TTL en 1 día).")
        return
    keys = table.query(
        KeyConditionExpression="PK = :pk", ExpressionAttributeValues={":pk": user_pk(USER)}
    )["Items"]
    with table.batch_writer() as batch:
        for item in keys:
            batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
    print(f"Limpieza: {len(keys)} ítems borrados.")


if __name__ == "__main__":
    main(keep="--keep" in sys.argv)
