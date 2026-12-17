"""Cotacao com precos do catalogo. O orcamento (billing) recebe estes valores no evento da saga."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from execution_service.application.catalog import require_products
from execution_service.application.ports import ProductRepository, ServiceRepository
from execution_service.domain.catalog import CatalogService, ProductLine, aggregate
from execution_service.domain.exceptions import NotFoundError, ValidationError

# Finalizar usa 2 operacoes por peca + execucao + outbox; a transacao do DynamoDB aceita 100.
MAX_PARTS = 49


@dataclass(frozen=True)
class QuoteLine:
    kind: str
    item_id: str
    name: str
    quantity: int
    unit_price: Decimal

    @property
    def total(self) -> Decimal:
        return self.unit_price * self.quantity


@dataclass(frozen=True)
class Quote:
    lines: tuple[QuoteLine, ...]
    parts: tuple[ProductLine, ...]

    @property
    def total(self) -> Decimal:
        return sum((line.total for line in self.lines), Decimal(0))


class QuoteService:
    def __init__(self, services: ServiceRepository, products: ProductRepository) -> None:
        self._services = services
        self._products = products

    def _service(self, service_id: str) -> CatalogService:
        service = self._services.get(service_id)
        if service is None:
            raise NotFoundError(f"Serviço não encontrado: {service_id}")
        return service

    def quote(self, service_ids: Sequence[str], extra_products: Sequence[ProductLine]) -> Quote:
        if len(set(service_ids)) != len(service_ids):
            raise ValidationError("Serviço repetido no orçamento")  # cobraria a mao de obra 2 vezes
        services = [self._service(service_id) for service_id in service_ids]
        parts = aggregate(
            [*(line for service in services for line in service.product_lines), *extra_products]
        )
        if not services and not parts:
            raise ValidationError("Informe ao menos um serviço ou produto")
        if len(parts) > MAX_PARTS:
            raise ValidationError(f"Máximo de {MAX_PARTS} peças diferentes por orçamento")
        products = require_products(self._products, (line.product_id for line in parts))
        lines = (
            *(QuoteLine("service", s.id, s.name, 1, s.base_price) for s in services),
            *(
                QuoteLine(
                    "product",
                    line.product_id,
                    products[line.product_id].name,
                    line.quantity,
                    products[line.product_id].unit_price,
                )
                for line in parts
            ),
        )
        return Quote(lines=lines, parts=parts)
