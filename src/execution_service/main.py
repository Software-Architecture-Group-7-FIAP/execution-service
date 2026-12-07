from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from threading import Event

from fastapi import FastAPI

from execution_service.adapters.dynamo.table import DynamoTable
from execution_service.api.errors import register_error_handlers
from execution_service.api.routers import executions, health, internal, products, services
from execution_service.application.ports import Clock
from execution_service.config import Settings, get_settings
from execution_service.runtime import Runtime, utc_now

# Encerrar no meio do long poll (20 s) faz o SQS entregar a mensagem a um pod morto, e ela so volta
# 60 s depois. Cabe nos 30 s que o Kubernetes espera.
SHUTDOWN_SECONDS = 25


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    runtime: Runtime = app.state.runtime
    stop = Event()
    consumer = runtime.start_messaging(stop) if runtime.settings.queue_name else None
    yield
    stop.set()
    if consumer is not None:
        consumer.join(SHUTDOWN_SECONDS)


def create_app(
    settings: Settings | None = None,
    table: DynamoTable | None = None,
    clock: Clock = utc_now,
) -> FastAPI:
    app = FastAPI(
        title="execution-service", version=version("execution-service"), lifespan=_lifespan
    )
    app.state.runtime = Runtime(settings or get_settings(), table, clock)
    register_error_handlers(app)
    for router in (health, services, products, executions, internal):
        app.include_router(router.router)
    return app


app = create_app()
