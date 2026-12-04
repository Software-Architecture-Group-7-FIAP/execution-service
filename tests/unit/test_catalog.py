from decimal import Decimal

import pytest

from execution_service.domain.catalog import CatalogService, Product, ProductLine, aggregate
from execution_service.domain.exceptions import ValidationError


def test_product_line_requires_positive_quantity() -> None:
    with pytest.raises(ValidationError):
        ProductLine("p1", 0)


def test_product_line_requires_product() -> None:
    with pytest.raises(ValidationError):
        ProductLine(" ", 1)


def test_aggregate_sums_quantities_per_product() -> None:
    lines = [ProductLine("b", 1), ProductLine("a", 2), ProductLine("b", 3)]

    assert aggregate(lines) == (ProductLine("a", 2), ProductLine("b", 4))


def test_create_service_normalizes_and_generates_id() -> None:
    service = CatalogService.create(
        name="  Troca de óleo ",
        base_price=Decimal("120.00"),
        product_lines=(ProductLine("oil", 4),),
    )

    assert service.id
    assert service.name == "Troca de óleo"
    assert service.estimated_hours == Decimal(1)
    assert service.product_lines == (ProductLine("oil", 4),)


@pytest.mark.parametrize(
    ("field", "value"),
    [("base_price", Decimal(0)), ("estimated_hours", Decimal("-1")), ("name", "")],
)
def test_service_rejects_invalid_values(field: str, value: object) -> None:
    data: dict[str, object] = {"name": "Revisão", "base_price": Decimal(10), field: value}
    with pytest.raises(ValidationError):
        CatalogService.create(**data)  # type: ignore[arg-type]


def test_service_rejects_repeated_product() -> None:
    with pytest.raises(ValidationError):
        CatalogService.create(
            name="Revisão",
            base_price=Decimal(10),
            product_lines=(ProductLine("p", 1), ProductLine("p", 2)),
        )


def test_update_service_returns_new_instance_and_keeps_omitted_fields() -> None:
    service = CatalogService.create(name="Revisão", base_price=Decimal(10), description="x")

    updated = service.update(base_price=Decimal(15), product_lines=(ProductLine("p", 1),))

    assert service.base_price == Decimal(10)
    assert updated.base_price == Decimal(15)
    assert updated.description == "x"
    assert updated.id == service.id


def test_create_product_normalizes_sku() -> None:
    product = Product.create(
        name="Filtro", sku=" fil-01 ", unit_price=Decimal("35.5"), initial_quantity=3
    )

    assert product.sku == "FIL-01"
    assert product.available_quantity == 3
    assert product.reserved_quantity == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"unit_price": Decimal(0)},
        {"sku": ""},
        {"initial_quantity": -1},
    ],
)
def test_product_rejects_invalid_values(changes: dict[str, object]) -> None:
    data: dict[str, object] = {"name": "Filtro", "sku": "F1", "unit_price": Decimal(1), **changes}
    with pytest.raises(ValidationError):
        Product.create(**data)  # type: ignore[arg-type]


def test_update_product_changes_only_details() -> None:
    product = Product.create(name="Filtro", sku="F1", unit_price=Decimal(1), initial_quantity=5)

    updated = product.update(name="Filtro de ar", unit_price=None, description="novo")

    assert updated.name == "Filtro de ar"
    assert updated.unit_price == Decimal(1)
    assert updated.description == "novo"
    assert updated.available_quantity == 5
