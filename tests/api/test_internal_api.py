from fastapi.testclient import TestClient

from tests.api.helpers import create_product, create_service


def test_internal_routes_require_token(client: TestClient) -> None:
    body = {"service_order_id": 1, "items": [{"product_id": "x", "quantity": 1}]}
    assert client.post("/internal/reservations", json=body).status_code == 401
    wrong = {"X-Internal-Token": "wrong"}
    assert client.post("/internal/reservations", json=body, headers=wrong).status_code == 401
    accented = {"X-Internal-Token": "é".encode()}
    assert client.post("/internal/reservations", json=body, headers=accented).status_code == 401


def test_reservation_is_refused_when_it_could_not_be_finished(
    client: TestClient, internal: dict[str, str]
) -> None:
    """Finalizar 50 pecas passaria do limite de 100 operacoes do DynamoDB."""
    items = [{"product_id": str(number), "quantity": 1} for number in range(50)]
    body = {"service_order_id": 1, "items": items}
    assert client.post("/internal/reservations", json=body, headers=internal).status_code == 422


def test_quote_prices_services_and_parts(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", price="30.00")
    filt = create_product(client, auth, "filter", price="25.50")
    service = create_service(client, auth, [{"product_id": oil["id"], "quantity": 4}])

    response = client.post(
        "/internal/quote",
        json={
            "service_ids": [service["id"]],
            "products": [
                {"product_id": filt["id"], "quantity": 1},
                {"product_id": oil["id"], "quantity": 1},
            ],
        },
        headers=internal,
    )

    assert response.status_code == 200, response.text
    quote = response.json()
    assert quote["total"] == "275.50"
    assert {(line["kind"], line["quantity"], line["total"]) for line in quote["lines"]} == {
        ("service", 1, "100.00"),
        ("product", 5, "150.00"),
        ("product", 1, "25.50"),
    }
    assert sorted(quote["parts"], key=lambda p: p["quantity"]) == [
        {"product_id": filt["id"], "quantity": 1},
        {"product_id": oil["id"], "quantity": 5},
    ]


def test_quote_requires_items_and_known_ids(client: TestClient, internal: dict[str, str]) -> None:
    empty = client.post("/internal/quote", json={}, headers=internal)
    unknown = client.post("/internal/quote", json={"service_ids": ["ghost"]}, headers=internal)
    unknown_product = client.post(
        "/internal/quote",
        json={"products": [{"product_id": "ghost", "quantity": 1}]},
        headers=internal,
    )

    assert empty.status_code == 422
    assert unknown.status_code == 404
    assert unknown_product.status_code == 404


def test_quote_limits_distinct_parts(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    products = [create_product(client, auth, f"part-{n}") for n in range(50)]
    lines = [{"product_id": product["id"], "quantity": 1} for product in products]

    over = client.post("/internal/quote", json={"products": lines}, headers=internal)
    limit = client.post("/internal/quote", json={"products": lines[1:]}, headers=internal)

    assert (over.status_code, limit.status_code) == (422, 200)


def _reserve(client: TestClient, internal: dict[str, str], order_id: int, items: list) -> dict:
    response = client.post(
        "/internal/reservations",
        json={"service_order_id": order_id, "items": items},
        headers=internal,
    )
    assert response.status_code == 200, response.text
    return response.json()


def _stock(client: TestClient, auth: dict[str, str], product_id: object) -> tuple[int, int]:
    product = client.get(f"/products/{product_id}", headers=auth).json()
    return product["available_quantity"], product["reserved_quantity"]


def test_reserve_moves_stock_and_is_idempotent(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    items = [{"product_id": oil["id"], "quantity": 4}]

    first = _reserve(client, internal, 7, items)
    second = _reserve(client, internal, 7, items)

    assert first["status"] == "RESERVED"
    assert first["reservations"] == [
        {"service_order_id": 7, "product_id": oil["id"], "quantity": 4, "status": "ACTIVE"}
    ]
    assert second == first
    other = {"service_order_id": 7, "items": [{"product_id": oil["id"], "quantity": 1}]}
    assert client.post("/internal/reservations", json=other, headers=internal).status_code == 409
    assert _stock(client, auth, oil["id"]) == (6, 4)
    listed = client.get("/internal/reservations/7", headers=internal).json()
    assert listed == first["reservations"]


def test_reserve_reports_shortage_without_touching_stock(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    filt = create_product(client, auth, "filter", quantity=1)

    result = _reserve(
        client,
        internal,
        8,
        [{"product_id": oil["id"], "quantity": 2}, {"product_id": filt["id"], "quantity": 3}],
    )

    assert result["status"] == "SHORTAGE"
    assert result["shortages"] == [{"product_id": filt["id"], "requested": 3, "available": 1}]
    assert _stock(client, auth, oil["id"]) == (10, 0)
    assert client.get("/internal/reservations/8", headers=internal).json() == []

    client.post(f"/products/{filt['id']}/restock", json={"quantity": 2}, headers=auth)
    retry = _reserve(
        client,
        internal,
        8,
        [{"product_id": oil["id"], "quantity": 2}, {"product_id": filt["id"], "quantity": 3}],
    )
    assert retry["status"] == "RESERVED"


def test_reserve_unknown_product_is_404(client: TestClient, internal: dict[str, str]) -> None:
    response = client.post(
        "/internal/reservations",
        json={"service_order_id": 1, "items": [{"product_id": "ghost", "quantity": 1}]},
        headers=internal,
    )

    assert response.status_code == 404


def test_release_returns_stock_and_is_idempotent(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    _reserve(client, internal, 9, [{"product_id": oil["id"], "quantity": 4}])

    first = client.delete("/internal/reservations/9", headers=internal)
    second = client.delete("/internal/reservations/9", headers=internal)

    assert first.status_code == 200
    assert [r["status"] for r in first.json()] == ["RELEASED"]
    assert second.json() == []
    assert _stock(client, auth, oil["id"]) == (10, 0)

    again = _reserve(client, internal, 9, [{"product_id": oil["id"], "quantity": 1}])
    assert again["status"] == "RESERVED"
    assert _stock(client, auth, oil["id"]) == (9, 1)


def test_product_with_active_reservation_cannot_be_deleted(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil", quantity=10)
    _reserve(client, internal, 3, [{"product_id": oil["id"], "quantity": 1}])

    assert client.delete(f"/products/{oil['id']}", headers=auth).status_code == 409


def test_quote_rejects_repeated_service(
    client: TestClient, auth: dict[str, str], internal: dict[str, str]
) -> None:
    oil = create_product(client, auth, "oil")
    service = create_service(client, auth, [{"product_id": oil["id"], "quantity": 1}])

    response = client.post(
        "/internal/quote", json={"service_ids": [service["id"], service["id"]]}, headers=internal
    )

    assert response.status_code == 422
