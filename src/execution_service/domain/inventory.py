"""Reserva de estoque por OS. Uma OS tem no maximo um conjunto de reservas ativas."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from execution_service.domain.catalog import Product, ProductLine
from execution_service.domain.enums import ReservationStatus


@dataclass(frozen=True)
class Reservation:
    service_order_id: int
    product_id: str
    quantity: int
    status: ReservationStatus = ReservationStatus.ACTIVE

    @property
    def is_active(self) -> bool:
        return self.status == ReservationStatus.ACTIVE


@dataclass(frozen=True)
class Shortage:
    product_id: str
    requested: int
    available: int


@dataclass(frozen=True)
class ReservationResult:
    """RESERVED: reservas criadas (ou ja existentes). SHORTAGE: nada reservado; a saga leva a
    OS para "Aguardando compra"."""

    reservations: tuple[Reservation, ...] = ()
    shortages: tuple[Shortage, ...] = ()

    @property
    def status(self) -> str:
        return "SHORTAGE" if self.shortages else "RESERVED"


def shortages_for(
    requirements: Sequence[ProductLine], products: Mapping[str, Product]
) -> tuple[Shortage, ...]:
    return tuple(
        Shortage(line.product_id, line.quantity, products[line.product_id].available_quantity)
        for line in requirements
        if products[line.product_id].available_quantity < line.quantity
    )
