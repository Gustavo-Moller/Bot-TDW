import time

from fastapi import Request
from starlette.responses import RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

import config


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int):
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self._hits: dict[str, list[float]] = {}
        self._last_prune = 0.0
        self._max_keys = 5000

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window_start = now - self.window_seconds
        hits = [ts for ts in self._hits.get(key, []) if ts >= window_start]
        if len(hits) >= self.limit:
            self._hits[key] = hits
            return False
        hits.append(now)
        self._hits[key] = hits
        if now - self._last_prune > self.window_seconds and len(self._hits) > self._max_keys:
            stale_before = now - (self.window_seconds * 2)
            self._hits = {k: v for k, v in self._hits.items() if v and v[-1] >= stale_before}
            self._last_prune = now
        return True


def get_client_key(request: Request, prefix: str) -> str:
    host = "unknown"
    if bool(getattr(config, "PANEL_TRUST_PROXY_HEADERS", False)):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            host = forwarded.split(",")[0].strip() or host
        elif request.headers.get("x-real-ip"):
            host = request.headers.get("x-real-ip").strip() or host
    if host == "unknown" and request.client and request.client.host:
        host = request.client.host
    session = getattr(request, "session", {}) or {}
    provider = str(session.get("oauth_provider") or "anon")
    user = session.get("oauth_user") or {}
    user_id = str(user.get("id") or user.get("email") or "anon")
    return f"{prefix}:{host}:{provider}:{user_id}"


def is_logged_in(request: Request) -> bool:
    return bool(request.session.get("auth"))


def require_login(request: Request):
    if not is_logged_in(request):
        return RedirectResponse("/login", status_code=HTTP_303_SEE_OTHER)
    return None
