"""Recursos do processo criados sob demanda (tabela, segredos), para nao exigir AWS no import e
permitir injecao nos testes."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import cached_property

from execution_service.adapters.dynamo.table import DynamoTable, connect
from execution_service.application.ports import Clock
from execution_service.config import Settings, resolve


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass
class Runtime:
    settings: Settings
    _table: DynamoTable | None = field(default=None)
    clock: Clock = utc_now

    @cached_property
    def table(self) -> DynamoTable:
        return self._table if self._table is not None else connect(self.settings)

    def jwt_secret(self) -> str:
        return resolve(self.settings, self.settings.jwt_secret, self.settings.jwt_secret_parameter)

    def internal_token(self) -> str:
        return resolve(
            self.settings, self.settings.internal_token, self.settings.internal_token_parameter
        )
