from decimal import Decimal

from execution_service.application.messages import Message
from execution_service.application.ports import Clock, Notify, ProductRepository
from execution_service.domain.catalog import Product
from execution_service.domain.exceptions import NotFoundError
from execution_service.domain.validators import positive_int


class ProductService:
    def __init__(self, products: ProductRepository, clock: Clock, notify: Notify) -> None:
        self._products = products
        self._clock = clock
        self._notify = notify

    def create(
        self,
        name: str,
        sku: str,
        unit_price: Decimal,
        initial_quantity: int,
        description: str | None,
    ) -> Product:
        product = Product.create(name, sku, unit_price, initial_quantity, description)
        return self._products.add(product)

    def get(self, product_id: str) -> Product:
        product = self._products.get(product_id)
        if product is None:
            raise NotFoundError("Produto não encontrado")
        return product

    def list(self) -> list[Product]:
        return self._products.list()

    def update(
        self,
        product_id: str,
        *,
        name: str | None = None,
        unit_price: Decimal | None = None,
        description: str | None = None,
    ) -> Product:
        updated = self.get(product_id).update(
            name=name, unit_price=unit_price, description=description
        )
        return self._products.save_details(updated)

    def delete(self, product_id: str) -> None:
        self._products.delete(self.get(product_id))

    def restock(self, product_id: str, quantity: int) -> Product:
        """Reposicao (entrada de estoque). O evento faz a saga tentar de novo a reserva das OS em
        "Aguardando compra"."""
        amount = positive_int(quantity, "Quantidade inválida")
        event = Message.event("StockReplenished", self._clock(), product_id=product_id)
        product = self._products.restock(product_id, amount, event)
        self._notify()
        return product
