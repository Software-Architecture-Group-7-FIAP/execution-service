"""Comandos da saga recebidos do os-service. Todos podem ser repetidos: falha levanta excecao, a
mensagem volta para a fila e, depois de 5 tentativas, vai para a DLQ."""

from dataclasses import asdict

from pydantic import BaseModel

from execution_service.application.executions import ExecutionService
from execution_service.application.inventory import InventoryService
from execution_service.application.messages import Message
from execution_service.application.ports import Clock
from execution_service.domain.catalog import ProductLine
from execution_service.domain.enums import Priority
from execution_service.domain.exceptions import ValidationError


class _Item(BaseModel):
    product_id: str
    quantity: int


class _ReserveStock(BaseModel):
    items: list[_Item]


class _EnqueueExecution(BaseModel):
    priority: Priority


class CommandHandler:
    def __init__(
        self, inventory: InventoryService, executions: ExecutionService, clock: Clock
    ) -> None:
        self._inventory = inventory
        self._executions = executions
        self._clock = clock

    def handle(self, command: Message) -> Message | None:
        """Executa e devolve a resposta a publicar, se houver."""
        match command.type:
            case "ReserveStock":
                return self._reserve(command)
            case "EnqueueExecution":
                priority = _EnqueueExecution.model_validate(command.data).priority
                self._executions.enqueue(command.order_id(), priority, command.saga_id)
                return None
            case "CancelExecution":
                cancelled = self._executions.cancel(command.order_id(), command.saga_id)
                kind = "ExecutionCancelled" if cancelled else "ExecutionCancelRejected"
                return command.reply(kind, self._clock())
        raise ValidationError(f"Comando desconhecido: {command.type}")

    def _reserve(self, command: Message) -> Message:
        items = _ReserveStock.model_validate(command.data).items
        result = self._inventory.reserve(
            command.order_id(), [ProductLine(item.product_id, item.quantity) for item in items]
        )
        if result.shortages:
            shortages = [asdict(shortage) for shortage in result.shortages]
            return command.reply("StockShortage", self._clock(), shortages=shortages)
        return command.reply("StockReserved", self._clock())
