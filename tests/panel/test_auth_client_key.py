from types import SimpleNamespace

from panel import auth


class _Req:
    def __init__(self, headers: dict[str, str], client_host: str, session: dict):
        self.headers = headers
        self.client = SimpleNamespace(host=client_host)
        self.session = session


def test_get_client_key_ignores_forwarded_headers_when_disabled(monkeypatch):
    monkeypatch.setattr(auth.config, "PANEL_TRUST_PROXY_HEADERS", False)
    req = _Req(
        headers={"x-forwarded-for": "9.9.9.9", "x-real-ip": "8.8.8.8"},
        client_host="1.1.1.1",
        session={},
    )
    key = auth.get_client_key(req, "login")
    assert key.startswith("login:1.1.1.1:")


def test_get_client_key_uses_forwarded_headers_when_enabled(monkeypatch):
    monkeypatch.setattr(auth.config, "PANEL_TRUST_PROXY_HEADERS", True)
    req = _Req(
        headers={"x-forwarded-for": "9.9.9.9, 7.7.7.7"},
        client_host="1.1.1.1",
        session={},
    )
    key = auth.get_client_key(req, "login")
    assert key.startswith("login:9.9.9.9:")

