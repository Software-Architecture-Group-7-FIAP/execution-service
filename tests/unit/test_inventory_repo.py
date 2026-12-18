"""Condicoes do DynamoDB na reserva (moto)."""

from execution_service.adapters.dynamo.inventory_repo import DynamoInventoryRepository
from execution_service.adapters.dynamo.table import product_key, reservation_key
from execution_service.domain.catalog import ProductLine


def _seed(table: object, status: str) -> None:
    table.put_item(  # type: ignore[attr-defined]
        Item={**product_key("oil"), "available_quantity": 6, "reserved_quantity": 0}
    )
    table.put_item(  # type: ignore[attr-defined]
        Item={
            **reservation_key(5, "oil"),
            "service_order_id": 5,
            "product_id": "oil",
            "quantity": 4,
            "status": status,
        }
    )


def _available(table: object) -> int:
    return int(table.get_item(Key=product_key("oil"))["Item"]["available_quantity"])  # type: ignore[attr-defined]


def test_consumed_reservation_is_not_redone(table: object) -> None:
    _seed(table, "CONSUMED")

    redone = DynamoInventoryRepository(table).reserve(5, [ProductLine("oil", 4)])  # type: ignore[arg-type]

    assert redone is False
    assert _available(table) == 6


def test_released_reservation_can_be_redone(table: object) -> None:
    _seed(table, "RELEASED")

    redone = DynamoInventoryRepository(table).reserve(5, [ProductLine("oil", 4)])  # type: ignore[arg-type]

    assert redone is True
    assert _available(table) == 2
