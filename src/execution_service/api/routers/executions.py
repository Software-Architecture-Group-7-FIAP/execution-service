"""Fila e acompanhamento da execucao pelo mecanico/admin."""

from fastapi import APIRouter, Depends

from execution_service.api.deps import Executions, require_admin
from execution_service.api.schemas import ExecutionOut, FailIn

router = APIRouter(prefix="/executions", tags=["executions"], dependencies=[Depends(require_admin)])


@router.get("/queue", response_model=list[ExecutionOut])
def queue(executions: Executions) -> list[ExecutionOut]:
    """Execucoes nao finalizadas, por prioridade e ordem de chegada."""
    return [ExecutionOut.model_validate(execution) for execution in executions.queue()]


@router.get("/{service_order_id}", response_model=ExecutionOut)
def get_execution(service_order_id: int, executions: Executions) -> ExecutionOut:
    return ExecutionOut.model_validate(executions.get(service_order_id))


@router.post("/{service_order_id}/diagnosis", response_model=ExecutionOut)
def start_diagnosis(service_order_id: int, executions: Executions) -> ExecutionOut:
    return ExecutionOut.model_validate(executions.start_diagnosis(service_order_id))


@router.post("/{service_order_id}/repair", response_model=ExecutionOut)
def start_repair(service_order_id: int, executions: Executions) -> ExecutionOut:
    return ExecutionOut.model_validate(executions.start_repair(service_order_id))


@router.post("/{service_order_id}/fail", response_model=ExecutionOut)
def fail(service_order_id: int, body: FailIn, executions: Executions) -> ExecutionOut:
    """Reparo impossivel: devolve as pecas ao estoque e a saga reembolsa o cliente."""
    return ExecutionOut.model_validate(executions.fail(service_order_id, body.reason))


@router.post("/{service_order_id}/finish", response_model=ExecutionOut)
def finish(service_order_id: int, executions: Executions) -> ExecutionOut:
    """Finaliza e da baixa nas pecas reservadas da OS."""
    return ExecutionOut.model_validate(executions.finish(service_order_id))
