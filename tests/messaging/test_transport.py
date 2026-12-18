"""SQS/SNS FIFO (moto): consumo, outbox e queda entre gravar e publicar."""

import json
import time
from datetime import UTC, datetime
from threading import Event
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient

from execution_service.adapters.messaging import run_forever
from execution_service.application.messages import Message
from execution_service.config import Settings
from execution_service.main import create_app
from execution_service.runtime import Runtime
from tests.api.helpers import create_product
from tests.conftest import TABLE


class Broker:
    """Fila de comandos do servico + topico de eventos com uma fila que o observa."""

    def __init__(self) -> None:
        self.sqs: Any = boto3.client("sqs", region_name="us-east-1")
        sns = boto3.client("sns", region_name="us-east-1")
        self.commands = self._queue("commands.fifo", VisibilityTimeout="0")
        self.events = self._queue("events-observer.fifo")
        self.topic = sns.create_topic(Name="events.fifo", Attributes={"FifoTopic": "true"})[
            "TopicArn"
        ]
        arn = self.sqs.get_queue_attributes(QueueUrl=self.events, AttributeNames=["QueueArn"])
        sns.subscribe(
            TopicArn=self.topic,
            Protocol="sqs",
            Endpoint=arn["Attributes"]["QueueArn"],
            Attributes={"RawMessageDelivery": "true"},
        )

    def _queue(self, name: str, **attributes: str) -> str:
        created = self.sqs.create_queue(
            QueueName=name, Attributes={"FifoQueue": "true", **attributes}
        )
        return str(created["QueueUrl"])

    def send(self, body: str) -> None:
        self.sqs.send_message(
            QueueUrl=self.commands,
            MessageBody=body,
            MessageGroupId="7",
            MessageDeduplicationId=str(hash(body)),
        )

    def waiting(self) -> int:
        attributes = self.sqs.get_queue_attributes(
            QueueUrl=self.commands, AttributeNames=["ApproximateNumberOfMessages"]
        )
        return int(attributes["Attributes"]["ApproximateNumberOfMessages"])

    def published(self) -> list[dict]:
        found: list[dict] = []
        while batch := self.sqs.receive_message(QueueUrl=self.events).get("Messages"):
            for raw in batch:
                self.sqs.delete_message(QueueUrl=self.events, ReceiptHandle=raw["ReceiptHandle"])
                found = [*found, json.loads(raw["Body"])]
        return found


@pytest.fixture
def broker(table: object) -> Broker:
    return Broker()


@pytest.fixture
def runtime(client: TestClient, broker: Broker) -> Runtime:
    runtime: Runtime = client.app.state.runtime  # type: ignore[attr-defined]
    runtime.settings = runtime.settings.model_copy(
        update={"queue_name": "commands.fifo", "events_topic_arn": broker.topic}
    )
    return runtime


def _command(kind: str, **data: object) -> str:
    return Message(
        id="5f0c7f5e-0000-4000-8000-000000000001",
        type=kind,
        saga_id="saga-1",
        service_order_id=7,
        occurred_at=datetime.now(UTC),
        data=data,
    ).model_dump_json()


def test_worker_replies_then_deletes(runtime: Runtime, broker: Broker) -> None:
    broker.send(_command("CancelExecution"))

    runtime.worker.poll(wait_seconds=0)

    assert [event["type"] for event in broker.published()] == ["ExecutionCancelled"]
    assert broker.waiting() == 0


def test_worker_without_message_does_nothing(runtime: Runtime, broker: Broker) -> None:
    runtime.worker.poll(wait_seconds=0)

    assert broker.published() == []


def test_failed_command_stays_in_queue(runtime: Runtime, broker: Broker) -> None:
    broker.send("not json")

    with pytest.raises(ValueError):
        runtime.worker.poll(wait_seconds=0)

    assert broker.waiting() == 1
    assert broker.published() == []


def test_outbox_publishes_admin_actions_in_order(
    client: TestClient, runtime: Runtime, broker: Broker, auth: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=1)
    broker.send(_command("EnqueueExecution", priority="Normal"))
    runtime.worker.poll(wait_seconds=0)
    for step in ("diagnosis", "repair", "finish"):
        assert client.post(f"/executions/7/{step}", headers=auth).status_code == 200
    restock = client.post(f"/products/{oil['id']}/restock", json={"quantity": 2}, headers=auth)
    assert restock.json()["available_quantity"] == 3
    assert broker.published() == []  # ainda so no outbox, como numa queda antes de publicar

    runtime.relay.flush()
    runtime.relay.flush()

    events = broker.published()
    assert [(e["type"], e["service_order_id"], e["saga_id"]) for e in events] == [
        ("ExecutionStarted", 7, "saga-1"),
        ("ExecutionFinished", 7, "saga-1"),
        ("StockReplenished", None, None),
    ]
    assert runtime.outbox.pending() == []


def test_outbox_publishes_the_failed_repair_with_its_reason(
    client: TestClient, runtime: Runtime, broker: Broker, auth: dict[str, str]
) -> None:
    broker.send(_command("EnqueueExecution", priority="Normal"))
    runtime.worker.poll(wait_seconds=0)
    client.post("/executions/7/diagnosis", headers=auth)
    client.post("/executions/7/fail", json={"reason": "bloco trincado"}, headers=auth)

    runtime.relay.flush()

    started, failed = broker.published()
    assert (started["type"], failed["type"]) == ("ExecutionStarted", "ExecutionFailed")
    assert (failed["saga_id"], failed["data"]) == ("saga-1", {"reason": "bloco trincado"})


def test_execution_outside_saga_publishes_nothing(
    client: TestClient, runtime: Runtime, auth: dict[str, str], internal: dict[str, str]
) -> None:
    body = {"service_order_id": 9, "priority": "Normal"}
    client.post("/internal/executions", json=body, headers=internal)
    client.post("/executions/9/diagnosis", headers=auth)

    assert runtime.outbox.pending() == []


def test_loop_survives_errors() -> None:
    stop, calls = Event(), []

    def step() -> None:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        stop.set()

    run_forever("test", step, stop, backoff=0)

    assert len(calls) == 2


def test_shutdown_waits_for_the_consumer(table: object, monkeypatch: pytest.MonkeyPatch) -> None:
    finished = []

    def slow(name: str, step: object, stop: Event) -> None:
        stop.wait()
        time.sleep(0.2)
        finished.append(name)

    monkeypatch.setattr("execution_service.runtime.run_forever", slow)
    with TestClient(
        create_app(Settings(table_name=TABLE, queue_name="commands.fifo"), table=table)
    ):
        assert finished == []

    assert "consumidor" in finished


def test_app_consumes_in_background(
    broker: Broker,
    table: object,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "execution_service.main.SHUTDOWN_SECONDS", 0
    )  # o long poll do moto dura 20 s
    settings = Settings(table_name=TABLE, queue_name="commands.fifo", events_topic_arn=broker.topic)
    broker.send(_command("CancelExecution"))

    with TestClient(create_app(settings, table=table)):
        for _ in range(100):
            if events := broker.published():
                break
            Event().wait(0.05)

    assert [event["type"] for event in events] == ["ExecutionCancelled"]
