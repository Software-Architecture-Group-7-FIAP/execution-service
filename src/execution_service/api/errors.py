from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from execution_service.domain.exceptions import DomainError

_STATUS = {
    "validation_error": 422,
    "not_found": 404,
    "conflict": 409,
    "unauthorized": 401,
}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_: Request, error: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=_STATUS.get(error.code, 400),
            content={"detail": error.message, "code": error.code},
        )
