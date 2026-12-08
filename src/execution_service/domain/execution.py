"""Execucao de uma OS na oficina. O status oficial da OS pertence ao os-service; este agregado
acompanha a producao (fila -> diagnostico -> reparo -> finalizada) e gera os eventos da saga."""

from dataclasses import dataclass, replace
from datetime import datetime

from execution_service.domain.enums import PRIORITY_RANK, ExecutionStatus, Priority
from execution_service.domain.exceptions import ValidationError
from execution_service.domain.validators import positive_int

S = ExecutionStatus

NEXT_STATUS: dict[ExecutionStatus, ExecutionStatus] = {
    S.QUEUED: S.IN_DIAGNOSIS,
    S.IN_DIAGNOSIS: S.IN_REPAIR,
    S.IN_REPAIR: S.FINISHED,
}


@dataclass(frozen=True)
class Execution:
    service_order_id: int
    priority: Priority
    queued_at: datetime
    status: ExecutionStatus = S.QUEUED
    diagnosis_started_at: datetime | None = None
    repair_started_at: datetime | None = None
    finished_at: datetime | None = None
    saga_id: str | None = None

    @classmethod
    def enqueue(
        cls, service_order_id: int, priority: Priority, now: datetime, saga_id: str | None = None
    ) -> "Execution":
        positive_int(service_order_id, "OS inválida")
        return cls(
            service_order_id=service_order_id,
            priority=Priority(priority),
            queued_at=now,
            saga_id=saga_id,
        )

    @property
    def in_queue(self) -> bool:
        return self.status not in {S.FINISHED, S.CANCELLED}

    @property
    def is_cancelled(self) -> bool:
        return self.status == S.CANCELLED

    @property
    def queue_rank(self) -> int:
        return PRIORITY_RANK[self.priority]

    def _advance(self, to: ExecutionStatus, **changes: object) -> "Execution":
        if NEXT_STATUS.get(self.status) != to:
            raise ValidationError(
                f"Execução em '{self.status.value}' não pode ir para '{to.value}'"
            )
        return replace(self, status=to, **changes)

    def start_diagnosis(self, now: datetime) -> "Execution":
        return self._advance(S.IN_DIAGNOSIS, diagnosis_started_at=now)

    def start_repair(self, now: datetime) -> "Execution":
        return self._advance(S.IN_REPAIR, repair_started_at=now)

    def finish(self, now: datetime) -> "Execution":
        return self._advance(S.FINISHED, finished_at=now)

    def cancel(self) -> "Execution":
        """Compensacao da saga: so antes de a oficina comecar."""
        if self.status != S.QUEUED:
            raise ValidationError(f"Execução em '{self.status.value}' não pode ser cancelada")
        return replace(self, status=S.CANCELLED)

    def fail(self) -> "Execution":
        """A oficina comecou e nao consegue concluir."""
        if self.status not in {S.IN_DIAGNOSIS, S.IN_REPAIR}:
            raise ValidationError(f"Execução em '{self.status.value}' não está na oficina")
        return replace(self, status=S.CANCELLED)
