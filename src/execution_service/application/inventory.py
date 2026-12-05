"""Reserva, liberacao e consulta de estoque por OS. Idempotente: a saga (5.5) pode repetir
comandos sem efeito duplicado."""

from collections.abc import Sequence
from dataclasses import replace

from execution_service.application.catalog import require_products
from execution_service.application.ports import InventoryRepository, ProductRepository
from execution_service.domain.catalog import ProductLine, aggregate
from execution_service.domain.enums import ReservationStatus
from execution_service.domain.exceptions import ConflictError, ValidationError
from execution_service.domain.inventory import Reservation, ReservationResult, shortages_for


class InventoryService:
    def __init__(self, products: ProductRepository, inventory: InventoryRepository) -> None:
        self._products = products
        self._inventory = inventory

    def reservations(self, service_order_id: int) -> tuple[Reservation, ...]:
        return tuple(self._inventory.reservations(service_order_id))

    def _active(self, service_order_id: int) -> tuple[Reservation, ...]:
        return tuple(r for r in self.reservations(service_order_id) if r.is_active)

    def reserve(self, service_order_id: int, items: Sequence[ProductLine]) -> ReservationResult:
        requirements = aggregate(items)
        if not requirements:
            raise ValidationError("Informe ao menos um item para reservar")
        active = self._active(service_order_id)
        if active:
            return ReservationResult(reservations=active)

        ids = [line.product_id for line in requirements]
        shortages = shortages_for(requirements, require_products(self._products, ids))
        if shortages:
            return ReservationResult(shortages=shortages)
        if self._inventory.reserve(service_order_id, requirements):
            return ReservationResult(
                reservations=tuple(
                    Reservation(service_order_id, line.product_id, line.quantity)
                    for line in requirements
                )
            )

        # Transacao cancelada: outra reserva concorrente venceu. Reavalia o estado atual.
        active = self._active(service_order_id)
        if active:
            return ReservationResult(reservations=active)
        shortages = shortages_for(requirements, self._products.get_many(ids))
        if shortages:
            return ReservationResult(shortages=shortages)
        raise ConflictError("Estoque alterado durante a reserva; tente novamente")

    def release(self, service_order_id: int) -> tuple[Reservation, ...]:
        active = self._active(service_order_id)
        if active:
            self._inventory.release(service_order_id, active)
        return tuple(replace(r, status=ReservationStatus.RELEASED) for r in active)
