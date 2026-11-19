"""Consistent, safe error responses: {"error": {"code", "message", "details"?}}."""

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

log = get_logger(__name__)


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: object = None):
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details


def not_found(entity: str = "resource") -> AppError:
    # Same response for "missing" and "not yours" so IDs of other users' records do not leak.
    return AppError(status.HTTP_404_NOT_FOUND, "not_found", f"{entity} not found")


def forbidden(message: str = "You do not have permission for this action") -> AppError:
    return AppError(status.HTTP_403_FORBIDDEN, "forbidden", message)


def conflict(code: str, message: str, details: object = None) -> AppError:
    return AppError(status.HTTP_409_CONFLICT, code, message, details)


def bad_request(code: str, message: str, details: object = None) -> AppError:
    return AppError(status.HTTP_400_BAD_REQUEST, code, message, details)


def _body(code: str, message: str, details: object = None) -> dict:
    err: dict = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"error": err}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code, content=_body(exc.code, exc.message, exc.details)
        )

    @app.exception_handler(HTTPException)
    async def _http_error(_: Request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            body = _body(exc.detail["code"], exc.detail.get("message", ""))
        else:
            body = _body(f"http_{exc.status_code}", str(exc.detail))
        return JSONResponse(
            status_code=exc.status_code, content=body, headers=getattr(exc, "headers", None)
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {"loc": list(e.get("loc", [])), "msg": e.get("msg"), "type": e.get("type")}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=_body("validation_error", "The submitted data is invalid", details),
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", path=request.url.path)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_body("internal_error", "An unexpected error occurred"),
        )
