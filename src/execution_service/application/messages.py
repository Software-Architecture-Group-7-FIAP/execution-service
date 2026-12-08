"""Envelope das mensagens da saga. `saga_id` e o correlation id entre os servicos."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

from pydantic import BaseModel, ConfigDict

from execution_service.domain.exceptions import ValidationError


class Message(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    type: str
    saga_id: str | None = None
    service_order_id: int | None = None
    occurred_at: datetime
    data: dict[str, Any] = {}
    # Cabecalhos W3C do trace de quem gerou a mensagem.
    trace: dict[str, str] = {}

    @classmethod
    def event(
        cls,
        kind: str,
        now: datetime,
        saga_id: str | None = None,
        service_order_id: int | None = None,
        **data: Any,
    ) -> "Message":
        return cls(
            id=str(uuid4()),
            type=kind,
            saga_id=saga_id,
            service_order_id=service_order_id,
            occurred_at=now,
            data=data,
        )

    def reply(self, kind: str, now: datetime, **data: Any) -> "Message":
        """Id derivado do comando: repetir o comando repete a resposta, sem duplicar o efeito."""
        return Message(
            id=str(uuid5(UUID(self.id), kind)),
            type=kind,
            saga_id=self.saga_id,
            service_order_id=self.service_order_id,
            occurred_at=now,
            data=data,
        )

    @property
    def group(self) -> str:
        """Ordem FIFO por OS; eventos sem OS (reposicao) tem grupo proprio."""
        return "stock" if self.service_order_id is None else str(self.service_order_id)

    def order_id(self) -> int:
        if self.service_order_id is None:
            raise ValidationError(f"{self.type} sem OS")
        return self.service_order_id
