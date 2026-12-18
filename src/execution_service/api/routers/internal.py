"""API interna. Protegida por token compartilhado em header.

O os-service so chama /quote. As outras rotas sao para operacao e testes: usam os mesmos casos de
uso dos comandos da fila (application/commands.py), mas a saga nao fica sabendo.
"""

from fastapi import APIRouter, Depends

from execution_service.api.deps import Executions, Inventory, Quotes, require_internal_token
from execution_service.api.schemas import (
    EnqueueIn,
    ExecutionOut,
    ProductLineOut,
    QuoteIn,
    QuoteLineOut,
    QuoteOut,
    ReservationIn,
    ReservationOut,
    ReservationResultOut,
    ShortageOut,
)

router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_internal_token)]
)


@router.post("/quote", response_model=QuoteOut)
def quote(body: QuoteIn, quotes: Quotes) -> QuoteOut:
    result = quotes.quote(body.service_ids, [line.to_domain() for line in body.products])
    return QuoteOut(
        lines=[
            QuoteLineOut(
                kind=line.kind,
                item_id=line.item_id,
                name=line.name,
                quantity=line.quantity,
                unit_price=line.unit_price,
                total=line.total,
            )
            for line in result.lines
        ],
        parts=[ProductLineOut.model_validate(part) for part in result.parts],
        total=result.total,
    )


@router.post("/reservations", response_model=ReservationResultOut)
def reserve(body: ReservationIn, inventory: Inventory) -> ReservationResultOut:
    """RESERVED (tudo reservado, ou ja estava) ou SHORTAGE (nada reservado)."""
    result = inventory.reserve(body.service_order_id, [item.to_domain() for item in body.items])
    return ReservationResultOut(
        status=result.status,
        reservations=[ReservationOut.model_validate(r) for r in result.reservations],
        shortages=[ShortageOut.model_validate(s) for s in result.shortages],
    )


@router.get("/reservations/{service_order_id}", response_model=list[ReservationOut])
def list_reservations(service_order_id: int, inventory: Inventory) -> list[ReservationOut]:
    return [ReservationOut.model_validate(r) for r in inventory.reservations(service_order_id)]


@router.delete("/reservations/{service_order_id}", response_model=list[ReservationOut])
def release(service_order_id: int, inventory: Inventory) -> list[ReservationOut]:
    """Compensacao: devolve ao estoque as reservas ativas (vazio se nao havia)."""
    return [ReservationOut.model_validate(r) for r in inventory.release(service_order_id)]


@router.post("/executions", response_model=ExecutionOut)
def enqueue(body: EnqueueIn, executions: Executions) -> ExecutionOut:
    return ExecutionOut.model_validate(executions.enqueue(body.service_order_id, body.priority))
