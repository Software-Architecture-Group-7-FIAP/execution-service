"""Catalogo: servicos (mao de obra + pecas necessarias) e produtos (pecas/insumos com estoque).

Imutavel: alteracoes devolvem nova instancia. Quantidades em estoque mudam so pelo repositorio
(transacoes condicionais), nunca por update de detalhes.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import Decimal
from uuid import uuid4

from execution_service.domain.exceptions import ValidationError
from execution_service.domain.validators import (
    non_negative_int,
    optional_text,
    positive_decimal,
    positive_int,
    required_text,
)


@dataclass(frozen=True)
class ProductLine:
    product_id: str
    quantity: int

    def __post_init__(self) -> None:
        required_text(self.product_id, "Produto é obrigatório")
        positive_int(self.quantity, "Quantidade deve ser maior que zero")


def aggregate(lines: Sequence[ProductLine]) -> tuple[ProductLine, ...]:
    """Soma as quantidades por produto (ordem estavel por id)."""
    ids = sorted({line.product_id for line in lines})
    return tuple(
        ProductLine(pid, sum(line.quantity for line in lines if line.product_id == pid))
        for pid in ids
    )


@dataclass(frozen=True)
class CatalogService:
    id: str
    name: str
    base_price: Decimal
    estimated_hours: Decimal = Decimal(1)
    description: str | None = None
    product_lines: tuple[ProductLine, ...] = ()

    def __post_init__(self) -> None:
        required_text(self.name, "Nome do serviço é obrigatório")
        positive_decimal(self.base_price, "Preço base deve ser maior que zero")
        positive_decimal(self.estimated_hours, "Horas estimadas deve ser maior que zero")
        ids = [line.product_id for line in self.product_lines]
        if len(ids) != len(set(ids)):
            raise ValidationError("Produto repetido no serviço")

    @classmethod
    def create(
        cls,
        name: str,
        base_price: Decimal,
        estimated_hours: Decimal = Decimal(1),
        description: str | None = None,
        product_lines: Sequence[ProductLine] = (),
    ) -> "CatalogService":
        return cls(
            id=str(uuid4()),
            name=required_text(name, "Nome do serviço é obrigatório"),
            base_price=base_price,
            estimated_hours=estimated_hours,
            description=optional_text(description),
            product_lines=tuple(product_lines),
        )

    def update(
        self,
        *,
        name: str | None = None,
        base_price: Decimal | None = None,
        estimated_hours: Decimal | None = None,
        description: str | None = None,
        product_lines: Sequence[ProductLine] | None = None,
    ) -> "CatalogService":
        changes = {
            "name": required_text(name, "Nome do serviço é obrigatório")
            if name is not None
            else None,
            "base_price": base_price,
            "estimated_hours": estimated_hours,
            "description": optional_text(description),
            "product_lines": tuple(product_lines) if product_lines is not None else None,
        }
        return replace(self, **{key: value for key, value in changes.items() if value is not None})


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    sku: str
    unit_price: Decimal
    available_quantity: int = 0
    reserved_quantity: int = 0
    description: str | None = None

    def __post_init__(self) -> None:
        required_text(self.name, "Nome do produto é obrigatório")
        required_text(self.sku, "SKU é obrigatório")
        positive_decimal(self.unit_price, "Preço unitário deve ser maior que zero")
        non_negative_int(self.available_quantity, "Estoque não pode ser negativo")
        non_negative_int(self.reserved_quantity, "Reserva não pode ser negativa")

    @classmethod
    def create(
        cls,
        name: str,
        sku: str,
        unit_price: Decimal,
        initial_quantity: int = 0,
        description: str | None = None,
    ) -> "Product":
        return cls(
            id=str(uuid4()),
            name=required_text(name, "Nome do produto é obrigatório"),
            sku=required_text(sku, "SKU é obrigatório").upper(),
            unit_price=unit_price,
            available_quantity=initial_quantity,
            description=optional_text(description),
        )

    def update(
        self, *, name: str | None, unit_price: Decimal | None, description: str | None
    ) -> "Product":
        changes = {
            "name": required_text(name, "Nome do produto é obrigatório")
            if name is not None
            else None,
            "unit_price": unit_price,
            "description": optional_text(description),
        }
        return replace(self, **{key: value for key, value in changes.items() if value is not None})
