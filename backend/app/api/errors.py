from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.schemas import ErrorOut


class ApiError(Exception):
    def __init__(
        self, code: str, message: str, *, field: str | None = None, status: int = 422
    ) -> None:
        super().__init__(message)
        self.error = ErrorOut(code=code, field=field, message=message)
        self.status = status


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse({"error": exc.error.model_dump()}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = first.get("loc", ())
        error = ErrorOut(
            code="invalid_param",
            field=str(loc[-1]) if loc else None,
            message="Что-то не так с параметрами запроса",
        )
        return JSONResponse({"error": error.model_dump()}, status_code=422)
