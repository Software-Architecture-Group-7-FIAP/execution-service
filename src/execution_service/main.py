from importlib.metadata import version

from fastapi import FastAPI

from execution_service.adapters.dynamo.table import DynamoTable
from execution_service.api.errors import register_error_handlers
from execution_service.api.routers import executions, health, internal, products, services
from execution_service.application.ports import Clock
from execution_service.config import Settings, get_settings
from execution_service.runtime import Runtime, utc_now


def create_app(
    settings: Settings | None = None,
    table: DynamoTable | None = None,
    clock: Clock = utc_now,
) -> FastAPI:
    app = FastAPI(title="execution-service", version=version("execution-service"))
    app.state.runtime = Runtime(settings or get_settings(), table, clock)
    register_error_handlers(app)
    for router in (health, services, products, executions, internal):
        app.include_router(router.router)
    return app


app = create_app()
