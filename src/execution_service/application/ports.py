"""Portas da camada de aplicacao. O adapter DynamoDB as implementa."""

from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Protocol

from execution_service.application.messages import Message
from execution_service.domain.catalog import CatalogService, Product, ProductLine
from execution_service.domain.enums import ExecutionStatus
from execution_service.domain.execution import Execution
from execution_service.domain.inventory import Reservation

Clock = Callable[[], datetime]
# Avisa o relay de que ha evento novo no outbox.
Notify = Callable[[], None]


class ServiceRepository(Protocol):
    def add(self, service: CatalogService) -> CatalogService: ...
    def save(self, service: CatalogService) -> CatalogService: ...
    def get(self, service_id: str) -> CatalogService | None: ...
    def list(self) -> list[CatalogService]: ...
    def delete(self, service_id: str) -> None: ...


class ProductRepository(Protocol):
    def add(self, product: Product) -> Product: ...
    def save_details(self, product: Product) -> Product: ...
    def get(self, product_id: str) -> Product | None: ...
    def get_many(self, product_ids: Iterable[str]) -> dict[str, Product]: ...
    def list(self) -> list[Product]: ...
    def delete(self, product: Product) -> None: ...
    def restock(self, product_id: str, quantity: int, event: Message) -> Product: ...


class InventoryRepository(Protocol):
    def reservations(self, service_order_id: int) -> list[Reservation]: ...

    def reserve(self, service_order_id: int, requirements: Sequence[ProductLine]) -> bool:
        """Reserva tudo ou nada. False se a transacao foi cancelada (estoque ou concorrencia)."""
        ...

    def release(self, service_order_id: int, reservations: Sequence[Reservation]) -> None: ...


class ExecutionRepository(Protocol):
    def add(self, execution: Execution) -> bool:
        """False se a OS ja tem execucao nao cancelada."""
        ...

    def get(self, service_order_id: int) -> Execution | None: ...
    def save(
        self, execution: Execution, expected: ExecutionStatus, event: Message | None = None
    ) -> None:
        """Grava o evento no outbox na mesma transacao."""
        ...

    def cancel(
        self,
        execution: Execution,
        expected: ExecutionStatus,
        released: Sequence[Reservation],
        event: Message | None = None,
    ) -> None:
        """Cancela a execucao e libera as reservas na mesma transacao."""
        ...

    def finish(
        self,
        execution: Execution,
        expected: ExecutionStatus,
        consumed: Sequence[Reservation],
        event: Message | None = None,
    ) -> None:
        """Finaliza e da baixa nas reservas ativas na mesma transacao."""
        ...

    def queue(self) -> list[Execution]: ...
