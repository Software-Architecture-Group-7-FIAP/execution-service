from fastapi.testclient import TestClient


def create_product(
    client: TestClient,
    auth: dict[str, str],
    sku: str,
    quantity: int = 10,
    price: str = "10.00",
) -> dict[str, object]:
    response = client.post(
        "/products",
        json={"name": f"Peça {sku}", "sku": sku, "unit_price": price, "initial_quantity": quantity},
        headers=auth,
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_service(
    client: TestClient,
    auth: dict[str, str],
    lines: list[dict[str, object]],
    price: str = "100.00",
) -> dict[str, object]:
    response = client.post(
        "/services",
        json={"name": "Troca de óleo", "base_price": price, "product_lines": lines},
        headers=auth,
    )
    assert response.status_code == 201, response.text
    return response.json()
