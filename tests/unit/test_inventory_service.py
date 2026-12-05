"""Reserva concorrente: a transacao foi cancelada e o servico reavalia o estado atual."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal

import pytest

from execution_service.application.inventory import InventoryService
from execution_service.domain.catalog import Product, ProductLine
from execution_service.domain.exceptions import ConflictError, ValidationError
from execution_service.domain.inventory import Reservation


@dataclass
class FakeProducts:
    """Devolve o estoque "antes" na primeira leitura e o "depois" nas seguintes."""

    snapshots: list[dict[str, Product]]
    reads: int = 0

    def get_many(self, product_ids: Iterable[str]) -> dict[str, Product]:
        snapshot = self.snapshots[min(self.reads, len(self.snapshots) - 1)]
        self.reads += 1
        return {pid: snapshot[pid] for pid in product_ids if pid in snapshot}


@dataclass
class FakeInventory:
    """Reserva sempre cancelada; reservas existentes mudam entre leituras."""

    reads: list[list[Reservation]] = field(default_factory=lambda: [[]])
    calls: int = 0

    def reservations(self, service_order_id: int) -> list[Reservation]:
        result = self.reads[min(self.calls, len(self.reads) - 1)]
        self.calls += 1
        return result

    def reserve(self, service_order_id: int, requirements: Sequence[ProductLine]) -> bool:
        return False

    def release(self, service_order_id: int, reservations: Sequence[Reservation]) -> None:
        raise AssertionError("não deveria liberar")


def _product(available: int) -> Product:
    return replace(
        Product.create(name="Óleo", sku="OIL", unit_price=Decimal(1), initial_quantity=available),
        id="oil",
    )


ITEMS = [ProductLine("oil", 2)]


def _service(products: FakeProducts, inventory: FakeInventory) -> InventoryService:
    return InventoryService(products, inventory)  # type: ignore[arg-type]


def test_concurrent_reservation_for_same_order_returns_winner() -> None:
    winner = Reservation(1, "oil", 2)
    inventory = FakeInventory(reads=[[], [winner]])

    result = _service(FakeProducts([{"oil": _product(5)}]), inventory).reserve(1, ITEMS)

    assert result.reservations == (winner,)


def test_concurrent_consumer_drained_stock_reports_shortage() -> None:
    products = FakeProducts([{"oil": _product(5)}, {"oil": _product(1)}])

    result = _service(products, FakeInventory()).reserve(1, ITEMS)

    assert result.status == "SHORTAGE"
    assert result.shortages[0].available == 1


def test_cancelled_without_explanation_is_conflict() -> None:
    with pytest.raises(ConflictError):
        _service(FakeProducts([{"oil": _product(5)}]), FakeInventory()).reserve(1, ITEMS)


def test_reserve_requires_items() -> None:
    with pytest.raises(ValidationError):
        _service(FakeProducts([{}]), FakeInventory()).reserve(1, [])
