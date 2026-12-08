from enum import StrEnum


class Priority(StrEnum):
    """Mesmos valores da prioridade da OS no os-service."""

    LOW = "Baixa"
    NORMAL = "Normal"
    HIGH = "Alta"
    URGENT = "Urgente"


PRIORITY_RANK: dict[Priority, int] = {
    Priority.URGENT: 0,
    Priority.HIGH: 1,
    Priority.NORMAL: 2,
    Priority.LOW: 3,
}


class ExecutionStatus(StrEnum):
    QUEUED = "Na fila"
    IN_DIAGNOSIS = "Em diagnóstico"
    IN_REPAIR = "Em reparo"
    FINISHED = "Finalizada"
    CANCELLED = "Cancelada"


class ReservationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RELEASED = "RELEASED"
    CONSUMED = "CONSUMED"
