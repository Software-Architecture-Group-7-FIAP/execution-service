"""Injecao de dependencias: repositorios sobre a tabela, servicos e autenticacao."""

import secrets
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from execution_service.adapters.dynamo.executions_repo import DynamoExecutionRepository
from execution_service.adapters.dynamo.inventory_repo import DynamoInventoryRepository
from execution_service.adapters.dynamo.products_repo import DynamoProductRepository
from execution_service.adapters.dynamo.services_repo import DynamoServiceRepository
from execution_service.adapters.security import verify_admin_token
from execution_service.application.catalog import CatalogAppService
from execution_service.application.executions import ExecutionService
from execution_service.application.inventory import InventoryService
from execution_service.application.products import ProductService
from execution_service.application.quote import QuoteService
from execution_service.domain.exceptions import UnauthorizedError
from execution_service.runtime import Runtime

_bearer = HTTPBearer(auto_error=False)


def _runtime(request: Request) -> Runtime:
    runtime: Runtime = request.app.state.runtime
    return runtime


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    if credentials is None:
        raise UnauthorizedError("Token ausente")
    return verify_admin_token(credentials.credentials, _runtime(request).jwt_secret())


def require_internal_token(
    request: Request, x_internal_token: Annotated[str | None, Header()] = None
) -> None:
    expected = _runtime(request).internal_token()
    if x_internal_token is None or not secrets.compare_digest(x_internal_token, expected):
        raise UnauthorizedError("Token interno inválido")


def get_catalog(request: Request) -> CatalogAppService:
    table = _runtime(request).table
    return CatalogAppService(DynamoServiceRepository(table), DynamoProductRepository(table))


def get_products(request: Request) -> ProductService:
    return ProductService(DynamoProductRepository(_runtime(request).table))


def get_quotes(request: Request) -> QuoteService:
    table = _runtime(request).table
    return QuoteService(DynamoServiceRepository(table), DynamoProductRepository(table))


def get_inventory(request: Request) -> InventoryService:
    table = _runtime(request).table
    return InventoryService(DynamoProductRepository(table), DynamoInventoryRepository(table))


def get_executions(request: Request) -> ExecutionService:
    runtime = _runtime(request)
    return ExecutionService(
        DynamoExecutionRepository(runtime.table),
        DynamoInventoryRepository(runtime.table),
        runtime.clock,
    )


Catalog = Annotated[CatalogAppService, Depends(get_catalog)]
Products = Annotated[ProductService, Depends(get_products)]
Quotes = Annotated[QuoteService, Depends(get_quotes)]
Inventory = Annotated[InventoryService, Depends(get_inventory)]
Executions = Annotated[ExecutionService, Depends(get_executions)]
