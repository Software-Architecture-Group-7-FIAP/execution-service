from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from execution_service.domain.catalog import Product, ProductLine
from execution_service.domain.enums import ExecutionStatus, Priority
from execution_service.domain.exceptions import ValidationError
from execution_service.domain.execution import Execution
from execution_service.domain.inventory import (
    Reservation,
    ReservationResult,
    Shortage,
    shortages_for,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _product(product_id: str, available: int) -> Product:
    product = Product.create(
        name=product_id, sku=product_id, unit_price=Decimal(1), initial_quantity=available
    )
    return replace(product, id=product_id)


def test_shortages_lists_only_products_without_enough_stock() -> None:
    products = {"a": _product("a", 5), "b": _product("b", 1)}

    shortages = shortages_for((ProductLine("a", 5), ProductLine("b", 2)), products)

    assert shortages == (Shortage("b", requested=2, available=1),)


def test_reservation_result_status() -> None:
    assert ReservationResult(reservations=(Reservation(1, "a", 1),)).status == "RESERVED"
    assert ReservationResult(shortages=(Shortage("a", 2, 1),)).status == "SHORTAGE"


def test_execution_follows_diagnosis_repair_finish() -> None:
    queued = Execution.enqueue(10, Priority.HIGH, NOW)

    diagnosing = queued.start_diagnosis(NOW + timedelta(minutes=1))
    repairing = diagnosing.start_repair(NOW + timedelta(minutes=2))
    finished = repairing.finish(NOW + timedelta(minutes=3))

    assert queued.status == ExecutionStatus.QUEUED
    assert queued.in_queue
    assert diagnosing.status == ExecutionStatus.IN_DIAGNOSIS
    assert repairing.repair_started_at == NOW + timedelta(minutes=2)
    assert finished.status == ExecutionStatus.FINISHED
    assert finished.finished_at == NOW + timedelta(minutes=3)
    assert not finished.in_queue


def test_execution_rejects_skipping_steps() -> None:
    queued = Execution.enqueue(10, Priority.NORMAL, NOW)

    with pytest.raises(ValidationError):
        queued.finish(NOW)
    with pytest.raises(ValidationError):
        queued.start_repair(NOW)


def test_execution_fails_only_while_in_the_workshop() -> None:
    queued = Execution.enqueue(10, Priority.NORMAL, NOW)
    diagnosing = queued.start_diagnosis(NOW)
    repairing = diagnosing.start_repair(NOW)

    assert diagnosing.fail().is_cancelled
    assert repairing.fail().is_cancelled
    for outside in (queued, repairing.finish(NOW), repairing.fail()):
        with pytest.raises(ValidationError):
            outside.fail()


def test_execution_rejects_invalid_order_id() -> None:
    with pytest.raises(ValidationError):
        Execution.enqueue(0, Priority.NORMAL, NOW)


def test_queue_rank_puts_urgent_first() -> None:
    urgent = Execution.enqueue(1, Priority.URGENT, NOW)
    low = Execution.enqueue(2, Priority.LOW, NOW)

    assert urgent.queue_rank < low.queue_rank
