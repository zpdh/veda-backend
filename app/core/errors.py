"""Application error model and FastAPI exception handlers.

Usage:
    from app.core.errors import AppError, Errors

    raise AppError(Errors.NOT_FOUND, "Objective not found.")
    raise AppError(Errors.PLAYER_NOT_FOUND, "Player not found.", {"player": name})

`Errors` enum members wrap an `ErrorDescription(status_code, error_code)`.
`AppError` accepts either an `Errors` member or an `ErrorDescription`.
The helpers (`not_found`, `player_not_found`, ...) are shorthand for common
cases and are exported for downstream feature slices.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from enum import Enum
from typing import cast

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ErrorDescription:
    status_code: int
    error_code: str


class Errors(Enum):
    INVALID_REQUEST = ErrorDescription(422, "ERR_INVALID_REQUEST")
    NOT_FOUND = ErrorDescription(404, "ERR_NOT_FOUND")
    PLAYER_NOT_FOUND = ErrorDescription(404, "ERR_PLAYER_NOT_FOUND")
    SNAPSHOT_UNAVAILABLE = ErrorDescription(503, "ERR_SNAPSHOT_UNAVAILABLE")
    UPSTREAM_UNAVAILABLE = ErrorDescription(502, "ERR_UPSTREAM_UNAVAILABLE")
    UPSTREAM_TIMEOUT = ErrorDescription(504, "ERR_UPSTREAM_TIMEOUT")
    RATE_LIMITED = ErrorDescription(429, "ERR_RATE_LIMITED")
    INTERNAL = ErrorDescription(500, "ERR_INTERNAL")


class AppError(Exception):
    status_code: int
    error_code: str
    message: str
    details: dict[str, object] | None
    headers: dict[str, str] | None

    def __init__(
        self,
        error: ErrorDescription | Errors,
        message: str,
        details: dict[str, object] | None = None,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        description = error.value if isinstance(error, Errors) else error
        self.status_code = description.status_code
        self.error_code = description.error_code
        self.message = message
        self.details = details
        self.headers = headers
        super().__init__(message)


class ErrorResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    error_code: str = Field(alias="errorCode")
    message: str
    details: dict[str, object] | None = None


def invalid_request(
    message: str = "Invalid request.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.INVALID_REQUEST, message, details)


def not_found(
    message: str = "Not found.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.NOT_FOUND, message, details)


def player_not_found(
    message: str = "Player not found.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.PLAYER_NOT_FOUND, message, details)


def snapshot_unavailable(
    message: str = "Snapshot is not available.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.SNAPSHOT_UNAVAILABLE, message, details)


def upstream_unavailable(
    message: str = "Upstream service is unavailable.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.UPSTREAM_UNAVAILABLE, message, details)


def upstream_timeout(
    message: str = "Upstream service timed out.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.UPSTREAM_TIMEOUT, message, details)


def rate_limited(
    message: str = "Rate limit exceeded.",
    details: dict[str, object] | None = None,
    *,
    retry_after_seconds: float | None = None,
) -> AppError:
    headers = None
    if retry_after_seconds is not None:
        headers = {"Retry-After": str(max(1, math.ceil(retry_after_seconds)))}
    return AppError(Errors.RATE_LIMITED, message, details, headers=headers)


def internal_error(
    message: str = "Internal Server Error.",
    details: dict[str, object] | None = None,
) -> AppError:
    return AppError(Errors.INTERNAL, message, details)


def _error_response(
    status_code: int,
    error_code: str,
    message: str,
    details: dict[str, object] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ErrorResponse(
        errorCode=error_code,
        message=message,
        details=details,
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json", by_alias=True),
        headers=headers,
    )


async def app_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    error = cast(AppError, exc)
    return _error_response(
        error.status_code,
        error.error_code,
        error.message,
        error.details,
        error.headers,
    )


async def validation_error_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    validation_error = cast(RequestValidationError, exc)
    return _error_response(
        Errors.INVALID_REQUEST.value.status_code,
        Errors.INVALID_REQUEST.value.error_code,
        "Invalid request.",
        {"errors": jsonable_encoder(validation_error.errors())},
    )


async def http_exception_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    http_error = cast(StarletteHTTPException, exc)
    status_code = http_error.status_code
    detail = http_error.detail
    message = detail if isinstance(detail, str) and detail else None

    if status_code == 404:
        description = Errors.NOT_FOUND.value
        message = message or "Not Found."
    elif status_code == 429:
        description = Errors.RATE_LIMITED.value
        message = message or "Rate limit exceeded."
    elif 400 <= status_code < 500:
        description = Errors.INVALID_REQUEST.value
        message = message or "Invalid request."
    else:
        description = Errors.INTERNAL.value
        message = "Internal Server Error."

    return _error_response(
        description.status_code,
        description.error_code,
        message,
    )


async def unhandled_exception_handler(
    _request: Request,
    exc: Exception,
) -> JSONResponse:
    logger.exception("Unhandled exception", exc_info=exc)
    description = Errors.INTERNAL.value
    return _error_response(
        description.status_code,
        description.error_code,
        "Internal Server Error.",
    )
