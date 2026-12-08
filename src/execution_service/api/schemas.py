"""Contratos HTTP. Tipos e limites aqui; regras de negocio ficam no dominio."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from execution_service.domain.catalog import ProductLine
from execution_service.domain.enums import ExecutionStatus, Priority, ReservationStatus

Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Hours = Annotated[Decimal, Field(gt=0, max_digits=6, decimal_places=2)]
Name = Annotated[str, Field(max_length=120)]
Description = Annotated[str, Field(max_length=500)]
# Mesmo limite de MAX_PARTS (application/quote.py): com mais pecas, a OS nao poderia ser finalizada.
MAX_LINES = 49


class OrmModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProductLineIn(BaseModel):
    product_id: Annotated[str, Field(min_length=1, max_length=64)]
    quantity: Annotated[int, Field(gt=0, le=10_000)]

    def to_domain(self) -> ProductLine:
        return ProductLine(self.product_id, self.quantity)


class ProductLineOut(OrmModel):
    product_id: str
    quantity: int


class ServiceIn(BaseModel):
    name: Name
    base_price: Money
    estimated_hours: Hours = Decimal(1)
    description: Description | None = None
    product_lines: Annotated[list[ProductLineIn], Field(max_length=MAX_LINES)] = []


class ServiceUpdate(BaseModel):
    name: Name | None = None
    base_price: Money | None = None
    estimated_hours: Hours | None = None
    description: Description | None = None
    product_lines: Annotated[list[ProductLineIn], Field(max_length=MAX_LINES)] | None = None


class ServiceOut(OrmModel):
    id: str
    name: str
    base_price: Decimal
    estimated_hours: Decimal
    description: str | None
    product_lines: list[ProductLineOut]


class ProductIn(BaseModel):
    name: Name
    sku: Annotated[str, Field(min_length=1, max_length=40)]
    unit_price: Money
    initial_quantity: Annotated[int, Field(ge=0, le=1_000_000)] = 0
    description: Description | None = None


class ProductUpdate(BaseModel):
    name: Name | None = None
    unit_price: Money | None = None
    description: Description | None = None


class ProductOut(OrmModel):
    id: str
    name: str
    sku: str
    unit_price: Decimal
    available_quantity: int
    reserved_quantity: int
    description: str | None


class RestockIn(BaseModel):
    quantity: Annotated[int, Field(gt=0, le=1_000_000)]


class QuoteIn(BaseModel):
    service_ids: Annotated[list[str], Field(max_length=MAX_LINES)] = []
    products: Annotated[list[ProductLineIn], Field(max_length=MAX_LINES)] = []


class QuoteLineOut(BaseModel):
    kind: str
    item_id: str
    name: str
    quantity: int
    unit_price: Decimal
    total: Decimal


class QuoteOut(BaseModel):
    lines: list[QuoteLineOut]
    parts: list[ProductLineOut]
    total: Decimal


class ReservationIn(BaseModel):
    service_order_id: Annotated[int, Field(gt=0)]
    items: Annotated[list[ProductLineIn], Field(min_length=1, max_length=MAX_LINES)]


class ReservationOut(OrmModel):
    service_order_id: int
    product_id: str
    quantity: int
    status: ReservationStatus


class ShortageOut(OrmModel):
    product_id: str
    requested: int
    available: int


class ReservationResultOut(BaseModel):
    status: str
    reservations: list[ReservationOut]
    shortages: list[ShortageOut]


class EnqueueIn(BaseModel):
    service_order_id: Annotated[int, Field(gt=0)]
    priority: Priority = Priority.NORMAL


class FailIn(BaseModel):
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class ExecutionOut(OrmModel):
    service_order_id: int
    priority: Priority
    status: ExecutionStatus
    queued_at: datetime
    diagnosis_started_at: datetime | None
    repair_started_at: datetime | None
    finished_at: datetime | None
