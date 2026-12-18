"""Single-table DynamoDB: chaves, conversoes e helpers compartilhados pelos repositorios.

| Entidade  | PK              | SK                  | GSI1PK / GSI1SK                     |
|-----------|-----------------|---------------------|-------------------------------------|
| Servico   | SERVICE#<id>    | META                | SERVICES / <nome>                   |
| Produto   | PRODUCT#<id>    | META                | PRODUCTS / <nome>                   |
| SKU       | SKU#<sku>       | META                | -                                   |
| Reserva   | ORDER#<os_id>   | RESERVATION#<prod>  | -                                   |
| Execucao  | ORDER#<os_id>   | EXECUTION           | QUEUE / <rank>#<queued_at> (na fila)|
| Outbox    | OUTBOX          | <ocorrido_em>#<id>  | -                                   |
"""

import time
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

import boto3
from botocore.exceptions import ClientError

from execution_service.config import Settings
from execution_service.domain.exceptions import ConflictError

# boto3 nao tem tipos para o resource Table; o alias deixa explicito onde ele circula.
DynamoTable = Any
Item = Mapping[str, Any]

GSI1 = "GSI1"
CENTS = Decimal("0.01")
TRANSACT_ATTEMPTS = 4


def connect(settings: Settings) -> DynamoTable:
    resource = boto3.resource(
        "dynamodb", region_name=settings.aws_region, endpoint_url=settings.dynamodb_endpoint_url
    )
    return resource.Table(settings.table_name)


def key(pk: str, sk: str = "META") -> dict[str, str]:
    return {"PK": pk, "SK": sk}


def service_key(service_id: str) -> dict[str, str]:
    return key(f"SERVICE#{service_id}")


def product_key(product_id: str) -> dict[str, str]:
    return key(f"PRODUCT#{product_id}")


def sku_key(sku: str) -> dict[str, str]:
    return key(f"SKU#{sku}")


def order_pk(service_order_id: int) -> str:
    return f"ORDER#{service_order_id}"


def reservation_key(service_order_id: int, product_id: str) -> dict[str, str]:
    return key(order_pk(service_order_id), f"RESERVATION#{product_id}")


def execution_key(service_order_id: int) -> dict[str, str]:
    return key(order_pk(service_order_id), "EXECUTION")


def money(value: Decimal) -> Decimal:
    """DynamoDB normaliza numeros (30.00 -> 30); dinheiro volta sempre com 2 casas."""
    return Decimal(value).quantize(CENTS)


def to_iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def from_iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def error_code(error: ClientError) -> str:
    return str(error.response.get("Error", {}).get("Code", ""))


def is_condition_failure(error: ClientError) -> bool:
    return error_code(error) == "ConditionalCheckFailedException" or (
        "ConditionalCheckFailed" in _cancellation_reasons(error)
    )


def _cancellation_reasons(error: ClientError) -> set[str]:
    reasons: Any = error.response.get("CancellationReasons", [])
    return {str(reason.get("Code")) for reason in reasons}


def query_all(table: DynamoTable, **kwargs: Any) -> list[Item]:
    """Query paginada ate o fim (volumes pequenos: catalogo, fila, reservas de uma OS)."""
    response = table.query(**kwargs)
    items = list(response.get("Items", []))
    while "LastEvaluatedKey" in response:
        response = table.query(**kwargs, ExclusiveStartKey=response["LastEvaluatedKey"])
        items = [*items, *response.get("Items", [])]
    return items


def transact(table: DynamoTable, operations: list[dict[str, Any]], backoff: float = 0.05) -> None:
    """TransactWriteItems pelo client do resource (aceita tipos Python nativos). Colisao com outra
    transacao (TransactionConflict) e repetida; o boto3 nao faz isso sozinho."""
    items = [
        {kind: {"TableName": table.name, **body} for kind, body in op.items()} for op in operations
    ]
    for attempt in range(TRANSACT_ATTEMPTS):
        try:
            table.meta.client.transact_write_items(TransactItems=items)
            return
        except ClientError as error:
            reasons = _cancellation_reasons(error)
            if "ConditionalCheckFailed" in reasons or "TransactionConflict" not in reasons:
                raise
            time.sleep(backoff * 2**attempt)
    raise ConflictError("Registro em uso por outra operação; tente novamente")
