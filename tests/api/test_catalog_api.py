from collections.abc import Callable

from fastapi.testclient import TestClient

from tests.api.helpers import create_product, create_service


def test_admin_routes_require_valid_token(
    client: TestClient, make_token: Callable[..., str]
) -> None:
    assert client.get("/products").status_code == 401
    wrong_secret = {
        "Authorization": f"Bearer {make_token('other-secret-0123456789abcdef0123456789')}"
    }
    assert client.get("/products", headers=wrong_secret).status_code == 401
    wrong_issuer = {"Authorization": f"Bearer {make_token(iss='someone')}"}
    assert client.get("/products", headers=wrong_issuer).status_code == 401


def test_product_crud(client: TestClient, auth: dict[str, str]) -> None:
    product = create_product(client, auth, "f-1", quantity=3, price="35.50")

    assert product["sku"] == "F-1"
    assert product["available_quantity"] == 3
    assert client.get(f"/products/{product['id']}", headers=auth).json()["name"] == "Peça f-1"

    updated = client.put(
        f"/products/{product['id']}", json={"unit_price": "40.00"}, headers=auth
    ).json()
    assert updated["unit_price"] == "40.00"
    assert updated["available_quantity"] == 3

    assert [p["id"] for p in client.get("/products", headers=auth).json()] == [product["id"]]
    assert client.delete(f"/products/{product['id']}", headers=auth).status_code == 204
    assert client.get(f"/products/{product['id']}", headers=auth).status_code == 404


def test_duplicate_sku_is_conflict(client: TestClient, auth: dict[str, str]) -> None:
    create_product(client, auth, "dup")

    response = client.post(
        "/products",
        json={"name": "Outra", "sku": "DUP", "unit_price": "1.00"},
        headers=auth,
    )

    assert response.status_code == 409


def test_sku_is_reusable_after_delete(client: TestClient, auth: dict[str, str]) -> None:
    product = create_product(client, auth, "reuse")
    client.delete(f"/products/{product['id']}", headers=auth)

    create_product(client, auth, "reuse")


def test_restock_adds_available_quantity(client: TestClient, auth: dict[str, str]) -> None:
    product = create_product(client, auth, "r-1", quantity=1)

    response = client.post(f"/products/{product['id']}/restock", json={"quantity": 4}, headers=auth)

    assert response.json()["available_quantity"] == 5
    missing = client.post("/products/nope/restock", json={"quantity": 1}, headers=auth)
    assert missing.status_code == 404


def test_missing_product_returns_404(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get("/products/nope", headers=auth).status_code == 404
    assert client.put("/products/nope", json={"name": "x"}, headers=auth).status_code == 404
    assert client.delete("/products/nope", headers=auth).status_code == 404


def test_service_crud_with_product_lines(client: TestClient, auth: dict[str, str]) -> None:
    oil = create_product(client, auth, "oil")
    service = create_service(client, auth, [{"product_id": oil["id"], "quantity": 4}])

    assert service["product_lines"] == [{"product_id": oil["id"], "quantity": 4}]
    assert service["estimated_hours"] == "1"

    updated = client.put(
        f"/services/{service['id']}",
        json={"name": "Troca de óleo e filtro", "product_lines": []},
        headers=auth,
    ).json()
    assert updated["name"] == "Troca de óleo e filtro"
    assert updated["product_lines"] == []
    assert updated["base_price"] == "100.00"

    assert len(client.get("/services", headers=auth).json()) == 1
    assert client.get(f"/services/{service['id']}", headers=auth).status_code == 200
    assert client.delete(f"/services/{service['id']}", headers=auth).status_code == 204
    assert client.get(f"/services/{service['id']}", headers=auth).status_code == 404
    assert client.delete(f"/services/{service['id']}", headers=auth).status_code == 404


def test_service_with_unknown_product_is_rejected(client: TestClient, auth: dict[str, str]) -> None:
    response = client.post(
        "/services",
        json={
            "name": "Revisão",
            "base_price": "10",
            "product_lines": [{"product_id": "ghost", "quantity": 1}],
        },
        headers=auth,
    )

    assert response.status_code == 404


def test_domain_validation_returns_422(client: TestClient, auth: dict[str, str]) -> None:
    response = client.post("/services", json={"name": "  ", "base_price": "10"}, headers=auth)

    assert response.status_code == 422
    assert response.json()["code"] == "validation_error"


def test_update_unknown_service_returns_404(client: TestClient, auth: dict[str, str]) -> None:
    assert client.put("/services/nope", json={"name": "x"}, headers=auth).status_code == 404
