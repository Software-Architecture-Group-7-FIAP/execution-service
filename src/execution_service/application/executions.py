from execution_service.application.ports import Clock, ExecutionRepository, InventoryRepository
from execution_service.domain.enums import Priority
from execution_service.domain.exceptions import NotFoundError
from execution_service.domain.execution import Execution


class ExecutionService:
    def __init__(
        self, executions: ExecutionRepository, inventory: InventoryRepository, clock: Clock
    ) -> None:
        self._executions = executions
        self._inventory = inventory
        self._clock = clock

    def enqueue(self, service_order_id: int, priority: Priority) -> Execution:
        execution = Execution.enqueue(service_order_id, priority, self._clock())
        if self._executions.add(execution):
            return execution
        return self.get(service_order_id)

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
        self._executions.save(updated, expected=current.status)
        return updated

    def start_repair(self, service_order_id: int) -> Execution:
        current = self.get(service_order_id)
        updated = current.start_repair(self._clock())
        self._executions.save(updated, expected=current.status)
        return updated

    def finish(self, service_order_id: int) -> Execution:
        current = self.get(service_order_id)
        finished = current.finish(self._clock())
        active = [r for r in self._inventory.reservations(service_order_id) if r.is_active]
        self._executions.finish(finished, expected=current.status, consumed=active)
        return finished
