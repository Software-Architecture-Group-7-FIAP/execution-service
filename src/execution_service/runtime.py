"""Recursos do processo criados sob demanda (tabela, segredos), para nao exigir AWS no import e
permitir injecao nos testes."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property
from threading import Event, Thread
from typing import Any

import boto3

from execution_service.adapters.dynamo.executions_repo import DynamoExecutionRepository
from execution_service.adapters.dynamo.inventory_repo import DynamoInventoryRepository
from execution_service.adapters.dynamo.outbox import DynamoOutbox
from execution_service.adapters.dynamo.products_repo import DynamoProductRepository
from execution_service.adapters.dynamo.table import DynamoTable, connect
from execution_service.adapters.messaging import OutboxRelay, SnsPublisher, SqsWorker, run_forever
from execution_service.application.commands import CommandHandler
from execution_service.application.executions import ExecutionService
from execution_service.application.inventory import InventoryService
from execution_service.application.ports import Clock
from execution_service.config import Settings, resolve


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Runtime:
    settings: Settings
    _table: DynamoTable | None = field(default=None)
    clock: Clock = utc_now
    outbox_signal: Event = field(default_factory=Event)

    @cached_property
    def table(self) -> DynamoTable:
        return self._table if self._table is not None else connect(self.settings)

    def jwt_secret(self) -> str:
        return resolve(self.settings, self.settings.jwt_secret, self.settings.jwt_secret_parameter)

    def internal_token(self) -> str:
        return resolve(
            self.settings, self.settings.internal_token, self.settings.internal_token_parameter
        )

    @cached_property
    def inventory(self) -> InventoryService:
        return InventoryService(
            DynamoProductRepository(self.table), DynamoInventoryRepository(self.table)
        )

    @cached_property
    def executions(self) -> ExecutionService:
        return ExecutionService(
            DynamoExecutionRepository(self.table),
            DynamoInventoryRepository(self.table),
            self.clock,
            self.outbox_signal.set,
        )

    @cached_property
    def commands(self) -> CommandHandler:
        return CommandHandler(self.inventory, self.executions, self.clock)

    @cached_property
    def outbox(self) -> DynamoOutbox:
        return DynamoOutbox(self.table)

    @cached_property
    def _sqs(self) -> Any:
        return boto3.client("sqs", region_name=self.settings.aws_region)

    @cached_property
    def _sns(self) -> Any:
        return boto3.client("sns", region_name=self.settings.aws_region)

    @cached_property
    def publisher(self) -> SnsPublisher:
        settings = self.settings
        topic_arn = settings.events_topic_arn or resolve(
            settings, None, settings.events_topic_arn_parameter
        )
        return SnsPublisher(self._sns, topic_arn)

    @cached_property
    def worker(self) -> SqsWorker:
        queue_url = self._sqs.get_queue_url(QueueName=self.settings.queue_name)["QueueUrl"]
        return SqsWorker(self._sqs, queue_url, self.commands.handle, self.publisher)

    @cached_property
    def relay(self) -> OutboxRelay:
        return OutboxRelay(self.outbox, self.publisher, self.outbox_signal)

    def start_messaging(self, stop: Event) -> Thread:
        """Os recursos sao criados dentro do laco: fila ainda inexistente vira nova tentativa.
        Os clients AWS, antes das threads: cria-los em paralelo nao e seguro no boto3."""
        _ = (self.table, self._sqs, self._sns)
        steps = {
            "consumidor": lambda: self.worker.poll(),
            "outbox": lambda: self.relay.wait_and_flush(),
        }
        consumer, relay = (
            Thread(target=run_forever, args=(name, step, stop), name=name, daemon=True)
            for name, step in steps.items()
        )
        consumer.start()
        relay.start()
        return consumer
