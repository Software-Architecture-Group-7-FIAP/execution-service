from execution_service.application.messages import Message
from execution_service.application.ports import (
    Clock,
    ExecutionRepository,
    InventoryRepository,
    Notify,
)
from execution_service.domain.enums import ExecutionStatus, Priority
from execution_service.domain.exceptions import ConflictError, NotFoundError
from execution_service.domain.execution import Execution
from execution_service.domain.inventory import Reservation


class ExecutionService:
    def __init__(
        self,
        executions: ExecutionRepository,
        inventory: InventoryRepository,
        clock: Clock,
        notify: Notify,
    ) -> None:
        self._executions = executions
        self._inventory = inventory
        self._clock = clock
        self._notify = notify

    def enqueue(
        self, service_order_id: int, priority: Priority, saga_id: str | None = None
    ) -> Execution:
        """Idempotente por saga, mesmo depois de cancelada. Outra saga so substitui a cancelada."""
        current = self._executions.get(service_order_id)
        if current is not None and current.saga_id == saga_id:
            return current
        execution = Execution.enqueue(service_order_id, priority, self._clock(), saga_id)
        if self._executions.add(execution):
            return execution
        winner = self.get(service_order_id)
        self._require_same_saga(winner, saga_id)
        return winner

    def cancel(self, service_order_id: int, saga_id: str | None) -> bool:
        """Compensacao: tira da fila e libera o estoque. False se a oficina ja comecou."""
        active = self._active(service_order_id)
        current = self._executions.get(service_order_id)
        if current is None or current.is_cancelled:
            if active:
                self._inventory.release(service_order_id, active)
            return True
        self._require_same_saga(current, saga_id)
        if current.status != ExecutionStatus.QUEUED:
            return False
        self._executions.cancel(current.cancel(), expected=current.status, released=active)
        return True

    @staticmethod
    def _require_same_saga(execution: Execution, saga_id: str | None) -> None:
        if execution.saga_id != saga_id:
            raise ConflictError(f"OS {execution.service_order_id} já tem execução de outra saga")

    def _active(self, service_order_id: int) -> list[Reservation]:
        return [r for r in self._inventory.reservations(service_order_id) if r.is_active]

    def _event(self, kind: str, execution: Execution, **data: str) -> Message | None:
        """Execucao criada fora da saga (API interna) nao gera evento."""
        if execution.saga_id is None:
            return None
        order_id = execution.service_order_id
        return Message.event(kind, self._clock(), execution.saga_id, order_id, **data)

    def get(self, service_order_id: int) -> Execution:
        execution = self._executions.get(service_order_id)
        if execution is None:
            raise NotFoundError("Execução não encontrada")
        return execution

    def queue(self) -> list[Execution]:
        return self._executions.queue()

    def start_diagnosis(self, service_order_id: int) -> Execution:
        current = self.get(service_order_id)
        updated = current.start_diagnosis(self._clock())
        event = self._event("ExecutionStarted", updated)
        self._executions.save(updated, expected=current.status, event=event)
        self._notify()
        return updated

    def start_repair(self, service_order_id: int) -> Execution:
        current = self.get(service_order_id)
        updated = current.start_repair(self._clock())
        self._executions.save(updated, expected=current.status)
        return updated

    def fail(self, service_order_id: int, reason: str) -> Execution:
        """Reparo impossivel: libera as pecas e avisa a saga, que reembolsa o cliente."""
        current = self.get(service_order_id)
        failed = current.fail()
        self._executions.cancel(
            failed,
            expected=current.status,
            released=self._active(service_order_id),
            event=self._event("ExecutionFailed", failed, reason=reason),
        )
        self._notify()
        return failed

    def finish(self, service_order_id: int) -> Execution:
        current = self.get(service_order_id)
        finished = current.finish(self._clock())
        self._executions.finish(
            finished,
            expected=current.status,
            consumed=self._active(service_order_id),
            event=self._event("ExecutionFinished", finished),
        )
        self._notify()
        return finished
