from collections.abc import Iterable, Sequence
from decimal import Decimal

from execution_service.application.ports import ProductRepository, ServiceRepository
from execution_service.domain.catalog import CatalogService, Product, ProductLine
from execution_service.domain.exceptions import NotFoundError


def require_products(products: ProductRepository, ids: Iterable[str]) -> dict[str, Product]:
    wanted = set(ids)
    found = products.get_many(wanted)
    missing = sorted(wanted - found.keys())
    if missing:
        raise NotFoundError(f"Produto(s) não encontrado(s): {', '.join(missing)}")
    return found


class CatalogAppService:
    def __init__(self, services: ServiceRepository, products: ProductRepository) -> None:
        self._services = services
        self._products = products

    def create(
        self,
        name: str,
        base_price: Decimal,
        estimated_hours: Decimal,
        description: str | None,
        product_lines: Sequence[ProductLine],
    ) -> CatalogService:
        service = CatalogService.create(
            name, base_price, estimated_hours, description, product_lines
        )
        require_products(self._products, (line.product_id for line in service.product_lines))
        return self._services.add(service)

    def get(self, service_id: str) -> CatalogService:
        service = self._services.get(service_id)
        if service is None:
            raise NotFoundError("Serviço não encontrado")
        return service

    def list(self) -> list[CatalogService]:
        return self._services.list()

    def update(
        self,
        service_id: str,
        *,
        name: str | None = None,
        base_price: Decimal | None = None,
        estimated_hours: Decimal | None = None,
        description: str | None = None,
        product_lines: Sequence[ProductLine] | None = None,
    ) -> CatalogService:
        updated = self.get(service_id).update(
            name=name,
            base_price=base_price,
            estimated_hours=estimated_hours,
            description=description,
            product_lines=product_lines,
        )
        require_products(self._products, (line.product_id for line in updated.product_lines))
        return self._services.save(updated)

    def delete(self, service_id: str) -> None:
        self._services.delete(self.get(service_id).id)
