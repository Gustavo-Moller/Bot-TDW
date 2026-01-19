import time

from fastapi import Request
from starlette.responses import RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self._hits: dict[str, list[float]] = {}

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window_start = now - self.window_seconds
        hits = [ts for ts in self._hits.get(key, []) if ts >= window_start]
        if len(hits) >= self.limit:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        return True


def get_client_key(request: Request, prefix: str) -> str:
    host = "unknown"
    if request.client and request.client.host:
        host = request.client.host
    return f"{prefix}:{host}"


def is_logged_in(request: Request) -> bool:
    return bool(request.session.get("auth"))


def require_login(request: Request):
    if not is_logged_in(request):
        return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
    return None
