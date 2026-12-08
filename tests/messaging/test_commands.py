"""Comandos da saga sobre a tabela (moto): efeitos, respostas e repeticao."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from execution_service.application.messages import Message
from execution_service.domain.exceptions import ConflictError, ValidationError
from execution_service.runtime import Runtime
from tests.api.helpers import create_product

SAGA = "saga-1"


def _command(
    kind: str, saga_id: str | None = SAGA, order: int | None = 7, **data: object
) -> Message:
    return Message(
        id=str(uuid4()),
        type=kind,
        saga_id=saga_id,
        service_order_id=order,
        occurred_at=datetime.now(UTC),
        data=data,
    )


@pytest.fixture
def runtime(client: TestClient) -> Runtime:
    return client.app.state.runtime  # type: ignore[attr-defined]


def _stock(client: TestClient, auth: dict[str, str], product: dict) -> tuple[int, int]:
    body = client.get(f"/products/{product['id']}", headers=auth).json()
    return body["available_quantity"], body["reserved_quantity"]


def _reserve(product: dict, quantity: int, **kwargs: object) -> Message:
    items = [{"product_id": product["id"], "quantity": quantity}]
    return _command("ReserveStock", items=items, **kwargs)  # type: ignore[arg-type]


def test_reserve_replies_and_repeats_with_the_same_id(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    command = _reserve(oil, 4)

    first, second = runtime.commands.handle(command), runtime.commands.handle(command)

    assert first is not None and second is not None
    assert (first.type, first.saga_id, first.service_order_id) == ("StockReserved", SAGA, 7)
    assert first.id == second.id != command.id
    assert _stock(client, auth, oil) == (6, 4)


def test_reserve_replies_shortage(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=1)

    reply = runtime.commands.handle(_reserve(oil, 4))

    assert reply is not None and reply.type == "StockShortage"
    assert reply.data == {"shortages": [{"product_id": oil["id"], "requested": 4, "available": 1}]}
    assert _stock(client, auth, oil) == (1, 0)


def test_cancel_queued_execution_releases_stock_and_leaves_queue(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    runtime.commands.handle(_reserve(oil, 4))
    assert runtime.commands.handle(_command("EnqueueExecution", priority="Alta")) is None
    cancel = _command("CancelExecution")

    first, second = runtime.commands.handle(cancel), runtime.commands.handle(cancel)

    assert first is not None and second is not None
    assert first.type == second.type == "ExecutionCancelled"
    assert _stock(client, auth, oil) == (10, 0)
    assert client.get("/executions/queue", headers=auth).json() == []
    assert client.get("/executions/7", headers=auth).json()["status"] == "Cancelada"
    assert client.post("/executions/7/diagnosis", headers=auth).status_code == 422


def test_cancel_without_execution_only_releases(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    runtime.commands.handle(_reserve(oil, 4))

    reply = runtime.commands.handle(_command("CancelExecution"))

    assert reply is not None and reply.type == "ExecutionCancelled"
    assert _stock(client, auth, oil) == (10, 0)


def test_second_saga_reuses_order_after_cancel(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    enqueue = _command("EnqueueExecution", priority="Alta")
    runtime.commands.handle(enqueue)
    runtime.commands.handle(_command("CancelExecution"))
    runtime.commands.handle(enqueue)  # repeticao da saga antiga nao ressuscita a execucao
    assert client.get("/executions/7", headers=auth).json()["status"] == "Cancelada"

    # Segunda saga cancelada antes de enfileirar: a execucao antiga nao impede a liberacao.
    runtime.commands.handle(_reserve(oil, 4, saga_id="saga-2"))
    runtime.commands.handle(_command("CancelExecution", saga_id="saga-2"))
    assert _stock(client, auth, oil) == (10, 0)

    runtime.commands.handle(_command("EnqueueExecution", saga_id="saga-3", priority="Normal"))
    assert client.get("/executions/7", headers=auth).json()["status"] == "Na fila"


def test_started_execution_rejects_cancel_and_keeps_stock(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    runtime.commands.handle(_reserve(oil, 4))
    runtime.commands.handle(_command("EnqueueExecution", priority="Alta"))
    client.post("/executions/7/diagnosis", headers=auth)

    reply = runtime.commands.handle(_command("CancelExecution"))

    assert reply is not None and reply.type == "ExecutionCancelRejected"
    assert _stock(client, auth, oil) == (6, 4)


def test_failed_repair_releases_stock_and_accepts_a_new_saga(
    client: TestClient, runtime: Runtime, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    runtime.commands.handle(_reserve(oil, 4))
    runtime.commands.handle(_command("EnqueueExecution", priority="Alta"))
    client.post("/executions/7/diagnosis", headers=auth)
    client.post("/executions/7/repair", headers=auth)

    failed = client.post("/executions/7/fail", json={"reason": "bloco trincado"}, headers=auth)

    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "Cancelada"
    assert _stock(client, auth, oil) == (10, 0)
    assert client.get("/executions/queue", headers=auth).json() == []
    late_cancel = runtime.commands.handle(_command("CancelExecution"))
    assert late_cancel is not None and late_cancel.type == "ExecutionCancelled"
    runtime.commands.handle(_command("EnqueueExecution", saga_id="saga-2", priority="Alta"))
    assert client.get("/executions/7", headers=auth).json()["status"] == "Na fila"


def test_other_saga_execution_is_a_conflict(runtime: Runtime) -> None:
    runtime.commands.handle(_command("EnqueueExecution", priority="Alta"))

    with pytest.raises(ConflictError):
        runtime.commands.handle(_command("EnqueueExecution", saga_id="saga-2", priority="Alta"))
    with pytest.raises(ConflictError):
        runtime.commands.handle(_command("CancelExecution", saga_id="saga-2"))


@pytest.mark.parametrize("command", [_command("Unknown"), _command("CancelExecution", order=None)])
def test_invalid_command_raises(runtime: Runtime, command: Message) -> None:
    with pytest.raises(ValidationError):
        runtime.commands.handle(command)
