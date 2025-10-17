import time
import uuid
from typing import Callable
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from ..logging_config import get_logger


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    def __init__(self, app):
        super().__init__(app)
        self._logger = get_logger("http")

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start = time.perf_counter()
        req_id = request.headers.get("x-request-id", str(uuid.uuid4()))
        response: Response
        try:
            response = await call_next(request)
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - start) * 1000)
            self._logger.exception(
                "request_error",
                method=request.method,
                path=request.url.path,
                req_id=req_id,
                elapsed_ms=elapsed_ms,
            )
            raise

        elapsed_ms = int((time.perf_counter() - start) * 1000)
        response.headers["x-request-id"] = req_id
        self._logger.info(
            "request_complete",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            req_id=req_id,
            elapsed_ms=elapsed_ms,
        )
        return response









