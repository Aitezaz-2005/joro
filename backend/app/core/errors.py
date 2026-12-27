"""Error envelope, application exception, and exception handlers."""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, cast

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_id import REQUEST_ID_HEADER, request_id_var

_log = structlog.get_logger("app.errors")


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loc: list[str | int]
    msg: str


class ErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    request_id: str
    details: list[ErrorDetail] | None = None


class ErrorEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    error: ErrorBody


class AppError(Exception):
    """Base application exception carrying a status, a code, and a message."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        details: list[ErrorDetail] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


STATUS_CODE_MAP: Mapping[int, str] = MappingProxyType(
    {
        400: "bad_request",
        401: "unauthenticated",
        403: "forbidden",
        404: "not_found",
        405: "method_not_allowed",
        409: "conflict",
        413: "payload_too_large",
        415: "unsupported_media_type",
        422: "validation_error",
        429: "rate_limited",
        500: "internal_error",
        503: "service_unavailable",
    }
)

_STATUS_MESSAGES: Mapping[int, str] = MappingProxyType(
    {
        400: "Bad request.",
        401: "Authentication required.",
        403: "Access denied.",
        404: "Resource not found.",
        405: "Method not allowed.",
        409: "Request conflicts with current state.",
        413: "Payload too large.",
        415: "Unsupported media type.",
        422: "Request validation failed.",
        429: "Too many requests.",
        500: "An unexpected error occurred.",
        503: "Service is not ready.",
    }
)

_GENERIC_CLIENT_MESSAGE = "Request could not be processed."
_GENERIC_SERVER_MESSAGE = "The server could not process the request."


def code_for_status(status: int) -> str:
    code = STATUS_CODE_MAP.get(status)
    if code is not None:
        return code
    return "client_error" if 400 <= status < 500 else "server_error"


def _message_for_status(status: int) -> str:
    message = _STATUS_MESSAGES.get(status)
    if message is not None:
        return message
    return _GENERIC_CLIENT_MESSAGE if 400 <= status < 500 else _GENERIC_SERVER_MESSAGE


def build_envelope(
    status: int,
    code: str,
    message: str,
    request_id: str,
    details: list[ErrorDetail] | None = None,
) -> ErrorEnvelope:
    # status is accepted so callers pass one consistent argument set; the body does not carry it.
    del status
    return ErrorEnvelope(
        error=ErrorBody(code=code, message=message, request_id=request_id, details=details)
    )


def _current_request_id(request: Request) -> str:
    state: Any = request.scope.get("state")
    if isinstance(state, dict):
        value = state.get("request_id")
        if isinstance(value, str):
            return value
    return request_id_var.get() or ""


def _respond(
    status: int,
    code: str,
    message: str,
    request: Request,
    details: list[ErrorDetail] | None = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    request_id = _current_request_id(request)
    envelope = build_envelope(status, code, message, request_id, details)
    out_headers = dict(headers) if headers else {}
    out_headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(
        status_code=status,
        content=envelope.model_dump(mode="json"),
        headers=out_headers,
    )


async def _app_error_handler(request: Request, exc: Exception) -> JSONResponse:
    err = cast(AppError, exc)
    log = _log.error if err.status >= 500 else _log.warning
    log("app_error", status=err.status, code=err.code, request_id=_current_request_id(request))
    return _respond(err.status, err.code, err.message, request, err.details, err.headers)


async def _validation_handler(request: Request, exc: Exception) -> JSONResponse:
    verr = cast(RequestValidationError, exc)
    details = [
        ErrorDetail(
            loc=[part if isinstance(part, int) else str(part) for part in err.get("loc", ())],
            msg=str(err.get("msg", "")),
        )
        for err in verr.errors()
    ]
    _log.info(
        "request_validation_failed",
        fields=[".".join(str(p) for p in d.loc) for d in details],
        request_id=_current_request_id(request),
    )
    return _respond(422, "validation_error", _message_for_status(422), request, details)


async def _http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    herr = cast(StarletteHTTPException, exc)
    status = herr.status_code
    return _respond(
        status,
        code_for_status(status),
        _message_for_status(status),
        request,
        headers=herr.headers,
    )


async def _unhandled_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = _current_request_id(request)
    # A logging failure must not hide the 500 envelope.
    with contextlib.suppress(Exception):
        _log.error("unhandled_exception", request_id=request_id, exc_info=exc)
    return _respond(500, "internal_error", _message_for_status(500), request)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(StarletteHTTPException, _http_exception_handler)
    app.add_exception_handler(Exception, _unhandled_handler)
