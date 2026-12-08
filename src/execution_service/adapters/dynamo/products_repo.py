from collections.abc import Iterable

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from execution_service.adapters.dynamo.outbox import outbox_put
from execution_service.adapters.dynamo.table import (
    GSI1,
    DynamoTable,
    Item,
    is_condition_failure,
    money,
    product_key,
    query_all,
    sku_key,
    transact,
)
from execution_service.application.messages import Message
from execution_service.domain.catalog import Product
from execution_service.domain.exceptions import ConflictError, NotFoundError


def _to_item(product: Product) -> dict[str, object]:
    return {
        **product_key(product.id),
        "GSI1PK": "PRODUCTS",
        "GSI1SK": product.name.lower(),
        "id": product.id,
        "name": product.name,
        "sku": product.sku,
        "unit_price": product.unit_price,
        "description": product.description,
        "available_quantity": product.available_quantity,
        "reserved_quantity": product.reserved_quantity,
    }


def from_item(item: Item) -> Product:
    return Product(
        id=item["id"],
        name=item["name"],
        sku=item["sku"],
        unit_price=money(item["unit_price"]),
        description=item.get("description"),
        available_quantity=int(item["available_quantity"]),
        reserved_quantity=int(item["reserved_quantity"]),
    )


class DynamoProductRepository:
    def __init__(self, table: DynamoTable) -> None:
        self._table = table

    def add(self, product: Product) -> Product:
        """Produto + guarda de SKU na mesma transacao: SKU unico sem indice extra."""
        try:
            transact(
                self._table,
                [
                    {
                        "Put": {
                            "Item": _to_item(product),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                    {
                        "Put": {
                            "Item": {**sku_key(product.sku), "product_id": product.id},
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                ],
            )
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError(f"SKU já cadastrado: {product.sku}") from error
            raise
        return product

    def save_details(self, product: Product) -> Product:
        try:
            response = self._table.update_item(
                Key=product_key(product.id),
                UpdateExpression="SET #n = :n, GSI1SK = :k, unit_price = :p, description = :d",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames={"#n": "name"},
                ExpressionAttributeValues={
                    ":n": product.name,
                    ":k": product.name.lower(),
                    ":p": product.unit_price,
                    ":d": product.description,
                },
                ReturnValues="ALL_NEW",
            )
        except ClientError as error:
            if is_condition_failure(error):
                raise NotFoundError("Produto não encontrado") from error
            raise
        return from_item(response["Attributes"])

    def get(self, product_id: str) -> Product | None:
        item = self._table.get_item(Key=product_key(product_id), ConsistentRead=True).get("Item")
        return from_item(item) if item else None

    def get_many(self, product_ids: Iterable[str]) -> dict[str, Product]:
        found = (self.get(product_id) for product_id in set(product_ids))
        return {product.id: product for product in found if product is not None}

    def list(self) -> list[Product]:
        items = query_all(
            self._table, IndexName=GSI1, KeyConditionExpression=Key("GSI1PK").eq("PRODUCTS")
        )
        return [from_item(item) for item in items]

    def delete(self, product: Product) -> None:
        try:
            transact(
                self._table,
                [
                    {
                        "Delete": {
                            "Key": product_key(product.id),
                            "ConditionExpression": "reserved_quantity = :zero",
                            "ExpressionAttributeValues": {":zero": 0},
                        }
                    },
                    {"Delete": {"Key": sku_key(product.sku)}},
                ],
            )
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError("Produto com reserva ativa não pode ser removido") from error
            raise

    def restock(self, product_id: str, quantity: int, event: Message) -> Product:
        update = {
            "Key": product_key(product_id),
            "UpdateExpression": "ADD available_quantity :q",
            "ConditionExpression": "attribute_exists(PK)",
            "ExpressionAttributeValues": {":q": quantity},
        }
        try:
            transact(self._table, [{"Update": update}, outbox_put(event)])
        except ClientError as error:
            if is_condition_failure(error):
                raise NotFoundError("Produto não encontrado") from error
            raise
        # A transacao nao devolve o item atualizado.
        product = self.get(product_id)
        if product is None:
            raise NotFoundError("Produto não encontrado")
        return product
