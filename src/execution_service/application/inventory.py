"""Reserva, liberacao e consulta de estoque por OS. Idempotente: a saga pode repetir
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

    @staticmethod
    def _existing(
        active: tuple[Reservation, ...], requirements: Sequence[ProductLine]
    ) -> ReservationResult:
        reserved = {(r.product_id, r.quantity) for r in active}
        if reserved != {(line.product_id, line.quantity) for line in requirements}:
            raise ConflictError("OS já tem reserva ativa com outros itens")
        return ReservationResult(reservations=active)

    def reserve(self, service_order_id: int, items: Sequence[ProductLine]) -> ReservationResult:
        requirements = aggregate(items)
        if not requirements:
            raise ValidationError("Informe ao menos um item para reservar")
        current = self.reservations(service_order_id)
        if any(r.status == ReservationStatus.CONSUMED for r in current):
            raise ConflictError("Peças desta OS já foram baixadas")
        active = tuple(r for r in current if r.is_active)
        if active:
            return self._existing(active, requirements)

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
            return self._existing(active, requirements)
        shortages = shortages_for(requirements, self._products.get_many(ids))
        if shortages:
            return ReservationResult(shortages=shortages)
        raise ConflictError("Estoque alterado durante a reserva; tente novamente")

    def release(self, service_order_id: int) -> tuple[Reservation, ...]:
        active = self._active(service_order_id)
        if active:
            self._inventory.release(service_order_id, active)
        return tuple(replace(r, status=ReservationStatus.RELEASED) for r in active)
