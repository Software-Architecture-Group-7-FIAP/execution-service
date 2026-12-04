from decimal import Decimal

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from execution_service.adapters.dynamo.table import (
    GSI1,
    DynamoTable,
    Item,
    is_condition_failure,
    money,
    query_all,
    service_key,
)
from execution_service.domain.catalog import CatalogService, ProductLine
from execution_service.domain.exceptions import ConflictError, NotFoundError


def _to_item(service: CatalogService) -> dict[str, object]:
    return {
        **service_key(service.id),
        "GSI1PK": "SERVICES",
        "GSI1SK": service.name.lower(),
        "id": service.id,
        "name": service.name,
        "description": service.description,
        "base_price": service.base_price,
        "estimated_hours": service.estimated_hours,
        "product_lines": [
            {"product_id": line.product_id, "quantity": line.quantity}
            for line in service.product_lines
        ],
    }


def _from_item(item: Item) -> CatalogService:
    return CatalogService(
        id=item["id"],
        name=item["name"],
        description=item.get("description"),
        base_price=money(item["base_price"]),
        estimated_hours=Decimal(item["estimated_hours"]),
        product_lines=tuple(
            ProductLine(line["product_id"], int(line["quantity"]))
            for line in item.get("product_lines", [])
        ),
    )


class DynamoServiceRepository:
    def __init__(self, table: DynamoTable) -> None:
        self._table = table

    def _put(self, service: CatalogService, condition: str) -> CatalogService:
        self._table.put_item(Item=_to_item(service), ConditionExpression=condition)
        return service

    def add(self, service: CatalogService) -> CatalogService:
        try:
            return self._put(service, "attribute_not_exists(PK)")
        except ClientError as error:
            if is_condition_failure(error):
                raise ConflictError("Serviço já existe") from error
            raise

    def save(self, service: CatalogService) -> CatalogService:
        try:
            return self._put(service, "attribute_exists(PK)")
        except ClientError as error:
            if is_condition_failure(error):
                raise NotFoundError("Serviço não encontrado") from error
            raise

    def get(self, service_id: str) -> CatalogService | None:
        item = self._table.get_item(Key=service_key(service_id)).get("Item")
        return _from_item(item) if item else None

    def list(self) -> list[CatalogService]:
        items = query_all(
            self._table, IndexName=GSI1, KeyConditionExpression=Key("GSI1PK").eq("SERVICES")
        )
        return [_from_item(item) for item in items]

    def delete(self, service_id: str) -> None:
        self._table.delete_item(Key=service_key(service_id))
