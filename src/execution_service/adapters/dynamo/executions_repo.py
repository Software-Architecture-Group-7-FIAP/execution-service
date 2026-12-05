from collections.abc import Sequence
from datetime import datetime

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from execution_service.adapters.dynamo.inventory_repo import consume_operations
from execution_service.adapters.dynamo.table import (
    GSI1,
    DynamoTable,
    Item,
    execution_key,
    from_iso,
    is_condition_failure,
    query_all,
    to_iso,
    transact,
)
from execution_service.domain.enums import ExecutionStatus, Priority
from execution_service.domain.exceptions import ConflictError
from execution_service.domain.execution import Execution
from execution_service.domain.inventory import Reservation


def _to_item(execution: Execution) -> dict[str, object]:
    # Indice esparso: a execucao finalizada sai da fila por nao ter GSI1PK.
    queue = (
        {
            "GSI1PK": "QUEUE",
            "GSI1SK": f"{execution.queue_rank}#{to_iso(execution.queued_at)}"
            f"#{execution.service_order_id:012d}",
        }
        if execution.in_queue
        else {}
    )
    return {
        **execution_key(execution.service_order_id),
        **queue,
        "service_order_id": execution.service_order_id,
        "priority": execution.priority.value,
        "status": execution.status.value,
        "queued_at": to_iso(execution.queued_at),
        "diagnosis_started_at": to_iso(execution.diagnosis_started_at),
        "repair_started_at": to_iso(execution.repair_started_at),
        "finished_at": to_iso(execution.finished_at),
    }


def _from_item(item: Item) -> Execution:
    return Execution(
        service_order_id=int(item["service_order_id"]),
        priority=Priority(item["priority"]),
        status=ExecutionStatus(item["status"]),
        queued_at=datetime.fromisoformat(item["queued_at"]),
        diagnosis_started_at=from_iso(item.get("diagnosis_started_at")),
        repair_started_at=from_iso(item.get("repair_started_at")),
        finished_at=from_iso(item.get("finished_at")),
    )


def _conditional_put(execution: Execution, expected: ExecutionStatus) -> dict[str, object]:
    return {
        "Item": _to_item(execution),
        "ConditionExpression": "#s = :expected",
        "ExpressionAttributeNames": {"#s": "status"},
        "ExpressionAttributeValues": {":expected": expected.value},
    }


class DynamoExecutionRepository:
    def __init__(self, table: DynamoTable) -> None:
        self._table = table

    def add(self, execution: Execution) -> bool:
        try:
            self._table.put_item(
                Item=_to_item(execution), ConditionExpression="attribute_not_exists(PK)"
            )
        except ClientError as error:
            if is_condition_failure(error):
                return False
            raise
        return True

    def get(self, service_order_id: int) -> Execution | None:
        item = self._table.get_item(Key=execution_key(service_order_id)).get("Item")
        return _from_item(item) if item else None

    def save(self, execution: Execution, expected: ExecutionStatus) -> None:
        try:
            self._table.put_item(**_conditional_put(execution, expected))
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError("Execução alterada por outra operação") from error
            raise

    def finish(
        self, execution: Execution, expected: ExecutionStatus, consumed: Sequence[Reservation]
    ) -> None:
        try:
            transact(
                self._table,
                [{"Put": _conditional_put(execution, expected)}, *consume_operations(consumed)],
            )
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError("Execução ou reservas alteradas; tente novamente") from error
            raise

    def queue(self) -> list[Execution]:
        items = query_all(
            self._table, IndexName=GSI1, KeyConditionExpression=Key("GSI1PK").eq("QUEUE")
        )
        return [_from_item(item) for item in items]
