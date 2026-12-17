from fastapi.testclient import TestClient

from tests.api.helpers import create_product


def _enqueue(client: TestClient, internal: dict[str, str], order_id: int, priority: str) -> dict:
    response = client.post(
        "/internal/executions",
        json={"service_order_id": order_id, "priority": priority},
        headers=internal,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_enqueue_is_idempotent(client: TestClient, internal: dict[str, str]) -> None:
    first = _enqueue(client, internal, 1, "Normal")
    second = _enqueue(client, internal, 1, "Urgente")

    assert first["status"] == "Na fila"
    assert second == first


def test_queue_orders_by_priority_then_arrival(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    _enqueue(client, internal, 1, "Normal")
    _enqueue(client, internal, 2, "Urgente")
    _enqueue(client, internal, 3, "Normal")
    _enqueue(client, internal, 4, "Baixa")

    queue = client.get("/executions/queue", headers=auth).json()

    assert [e["service_order_id"] for e in queue] == [2, 1, 3, 4]


def test_full_execution_consumes_reservations(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    client.post(
        "/internal/reservations",
        json={"service_order_id": 5, "items": [{"product_id": oil["id"], "quantity": 4}]},
        headers=internal,
    )
    _enqueue(client, internal, 5, "Alta")

    for step, status in (
        ("diagnosis", "Em diagnóstico"),
        ("repair", "Em reparo"),
        ("finish", "Finalizada"),
    ):
        response = client.post(f"/executions/5/{step}", headers=auth)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == status

    product = client.get(f"/products/{oil['id']}", headers=auth).json()
    assert (product["available_quantity"], product["reserved_quantity"]) == (6, 0)
    reservations = client.get("/internal/reservations/5", headers=internal).json()
    assert [r["status"] for r in reservations] == ["CONSUMED"]
    assert client.get("/executions/queue", headers=auth).json() == []
    assert client.get("/executions/5", headers=auth).json()["finished_at"] is not None
    assert client.delete("/internal/reservations/5", headers=internal).json() == []


def test_invalid_transition_and_unknown_execution(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    _enqueue(client, internal, 6, "Normal")

    assert client.post("/executions/6/finish", headers=auth).status_code == 422
    assert client.post("/executions/99/diagnosis", headers=auth).status_code == 404
    assert client.get("/executions/99", headers=auth).status_code == 404


def test_fail_needs_a_reason_and_a_started_execution(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    _enqueue(client, internal, 8, "Normal")
    reason = {"reason": "bloco trincado"}

    assert client.post("/executions/8/fail", json=reason, headers=auth).status_code == 422
    client.post("/executions/8/diagnosis", headers=auth)
    assert client.post("/executions/8/fail", json={"reason": "  "}, headers=auth).status_code == 422
    assert client.post("/executions/8/fail", json=reason).status_code == 401
    assert client.post("/executions/8/fail", json=reason, headers=auth).status_code == 200


def test_reserve_after_finish_is_conflict_and_keeps_stock(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    items = [{"product_id": oil["id"], "quantity": 4}]
    client.post(
        "/internal/reservations", json={"service_order_id": 5, "items": items}, headers=internal
    )
    _enqueue(client, internal, 5, "Alta")
    for step in ("diagnosis", "repair", "finish"):
        client.post(f"/executions/5/{step}", headers=auth)

    again = client.post(
        "/internal/reservations", json={"service_order_id": 5, "items": items}, headers=internal
    )

    assert again.status_code == 409
    product = client.get(f"/products/{oil['id']}", headers=auth).json()
    assert (product["available_quantity"], product["reserved_quantity"]) == (6, 0)
