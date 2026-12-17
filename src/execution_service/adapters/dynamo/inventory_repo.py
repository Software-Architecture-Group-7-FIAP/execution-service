"""Estoque com transacoes condicionais. O produto guarda `available_quantity` e
`reserved_quantity` (condition expression nao faz conta, entao "disponivel" e um atributo)."""

from collections.abc import Sequence
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from execution_service.adapters.dynamo.table import (
    DynamoTable,
    Item,
    is_condition_failure,
    order_pk,
    product_key,
    query_all,
    reservation_key,
    transact,
)
from execution_service.domain.catalog import ProductLine
from execution_service.domain.enums import ReservationStatus
from execution_service.domain.exceptions import ConflictError
from execution_service.domain.inventory import Reservation

Operation = dict[str, Any]
ACTIVE = ReservationStatus.ACTIVE.value
RELEASED = ReservationStatus.RELEASED.value


def _from_item(item: Item) -> Reservation:
    return Reservation(
        service_order_id=int(item["service_order_id"]),
        product_id=item["product_id"],
        quantity=int(item["quantity"]),
        status=ReservationStatus(item["status"]),
    )


def _set_status(reservation: Reservation, to: ReservationStatus) -> Operation:
    return {
        "Update": {
            "Key": reservation_key(reservation.service_order_id, reservation.product_id),
            "UpdateExpression": "SET #s = :to",
            "ConditionExpression": "#s = :active",
            "ExpressionAttributeNames": {"#s": "status"},
            "ExpressionAttributeValues": {":to": to.value, ":active": ACTIVE},
        }
    }


def _move_stock(product_id: str, available: int, reserved: int) -> Operation:
    return {
        "Update": {
            "Key": product_key(product_id),
            "UpdateExpression": "ADD available_quantity :a, reserved_quantity :r",
            "ConditionExpression": "attribute_exists(PK)",
            "ExpressionAttributeValues": {":a": available, ":r": reserved},
        }
    }


def consume_operations(reservations: Sequence[Reservation]) -> list[Operation]:
    """Baixa: a peca sai do estoque reservado (usado ao finalizar a execucao)."""
    return [
        op
        for r in reservations
        for op in (
            _set_status(r, ReservationStatus.CONSUMED),
            _move_stock(r.product_id, 0, -r.quantity),
        )
    ]


def release_operations(reservations: Sequence[Reservation]) -> list[Operation]:
    """Compensacao: a peca volta de reservada para disponivel."""
    return [
        op
        for r in reservations
        for op in (
            _set_status(r, ReservationStatus.RELEASED),
            _move_stock(r.product_id, r.quantity, -r.quantity),
        )
    ]


class DynamoInventoryRepository:
    def __init__(self, table: DynamoTable) -> None:
        self._table = table

    def reservations(self, service_order_id: int) -> list[Reservation]:
        items = query_all(
            self._table,
            KeyConditionExpression=Key("PK").eq(order_pk(service_order_id))
            & Key("SK").begins_with("RESERVATION#"),
            # O cancelamento da saga pode chegar milissegundos depois da reserva.
            ConsistentRead=True,
        )
        return [_from_item(item) for item in items]

    def reserve(self, service_order_id: int, requirements: Sequence[ProductLine]) -> bool:
        operations = [
            op
            for line in requirements
            for op in (
                {
                    "Update": {
                        "Key": product_key(line.product_id),
                        "UpdateExpression": "ADD available_quantity :neg, reserved_quantity :q",
                        "ConditionExpression": "available_quantity >= :q",
                        "ExpressionAttributeValues": {":q": line.quantity, ":neg": -line.quantity},
                    }
                },
                {
                    "Put": {
                        "Item": {
                            **reservation_key(service_order_id, line.product_id),
                            "service_order_id": service_order_id,
                            "product_id": line.product_id,
                            "quantity": line.quantity,
                            "status": ACTIVE,
                        },
                        # So reserva liberada pode ser refeita (ex.: OS volta de "Aguardando
                        # compra"). Ativa e baixada (CONSUMED) cancelam a transacao.
                        "ConditionExpression": "attribute_not_exists(PK) OR #s = :released",
                        "ExpressionAttributeNames": {"#s": "status"},
                        "ExpressionAttributeValues": {":released": RELEASED},
                    }
                },
            )
        ]
        try:
            transact(self._table, operations)
        except ClientError as error:
            if is_condition_failure(error):
                return False
            raise
        return True

    def release(self, service_order_id: int, reservations: Sequence[Reservation]) -> None:
        try:
            transact(self._table, release_operations(reservations))
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError(
                    f"Reservas da OS {service_order_id} mudaram; tente novamente"
                ) from error
            raise
