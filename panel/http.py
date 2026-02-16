import json
import logging
import time
import uuid
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse


class AppError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        error_code: str = "BAD_REQUEST",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = int(status_code)
        self.error_code = error_code


def _request_id(request: Request) -> str:
    value = getattr(request.state, "request_id", "") or ""
    return str(value).strip() or "-"


def _is_api_request(request: Request) -> bool:
    accept = str(request.headers.get("accept") or "").lower()
    requested_with = str(request.headers.get("x-requested-with") or "").lower()
    return (
        "application/json" in accept
        or requested_with in {"fetch", "xmlhttprequest"}
        or request.url.path.startswith("/guild/")
    )


def _log_json(logger: logging.Logger, payload: dict) -> None:
    logger.info(json.dumps(payload, ensure_ascii=True, separators=(",", ":")))


def install_http_layer(app: FastAPI) -> None:
    logger = logging.getLogger("panel.http")

    @app.middleware("http")
    async def request_context_middleware(request: Request, call_next):
        rid = str(request.headers.get("x-request-id") or "").strip() or str(uuid.uuid4())
        csp_nonce = secrets.token_urlsafe(16)
        request.state.request_id = rid
        request.state.csp_nonce = csp_nonce
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = int(response.status_code)
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            _log_json(
                logger,
                {
                    "message": "request.failed",
                    "request_id": rid,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": status_code,
                    "duration_ms": duration_ms,
                    "client_ip": request.client.host if request.client else "unknown",
                },
            )
            raise
        duration_ms = round((time.perf_counter() - started) * 1000, 2)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
        path = str(request.url.path or "")
        if path.startswith("/static/"):
            # Static assets are fingerprinted/versioned in URLs and can be cached long-term.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        elif path.startswith("/uploads/"):
            response.headers["Cache-Control"] = "public, max-age=3600"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "base-uri 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'self'; "
            "form-action 'self'; "
            f"script-src 'self' 'nonce-{csp_nonce}' https://cdn.tailwindcss.com https://unpkg.com https://cdn.jsdelivr.net; "
            "script-src-attr 'none'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: https:; "
            "connect-src 'self' https:; "
            "frame-src 'self'; "
            "manifest-src 'self';"
        )
        if str(request.url.scheme).lower() == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        _log_json(
            logger,
            {
                "message": "request.completed",
                "request_id": rid,
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "client_ip": request.client.host if request.client else "unknown",
            },
        )
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError):
        if _is_api_request(request):
            return JSONResponse(
                {
                    "status": "error",
                    "message": exc.message,
                    "data": None,
                    "errorCode": exc.error_code,
                    "requestId": _request_id(request),
                },
                status_code=exc.status_code,
            )
        return HTMLResponse(content=exc.message, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, _exc: Exception):
        if _is_api_request(request):
            return JSONResponse(
                {
                    "status": "error",
                    "message": "Erro interno do servidor.",
                    "data": None,
                    "errorCode": "INTERNAL_SERVER_ERROR",
                    "requestId": _request_id(request),
                },
                status_code=500,
            )
        return HTMLResponse(content="Erro interno do servidor.", status_code=500)
