import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from panel.routes import public


async def _async_return(value):
    return value


@pytest.mark.anyio
async def test_status_checks_marks_mercado_pago_ok_when_fully_configured(monkeypatch):
    monkeypatch.setattr(public.config, "MP_ACCESS_TOKEN", "token")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_SECRET", "secret")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_URL", "https://example.com/webhook")
    monkeypatch.setattr(public.bot, "is_ready", lambda: True)
    monkeypatch.setattr(public.database, "fetchone", lambda _query: (1,))
    monkeypatch.setattr(public, "list_vip_payment_gateways_with_token", lambda: _async_return([]))

    checks = await public._status_checks()
    assert checks["database"]["ok"] is True
    assert checks["mercado_pago"]["ok"] is True
    assert checks["discord"]["ok"] is True


@pytest.mark.anyio
async def test_status_checks_marks_mercado_pago_attention_when_missing(monkeypatch):
    monkeypatch.setattr(public.config, "MP_ACCESS_TOKEN", "")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_SECRET", "")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_URL", "")
    monkeypatch.setattr(public.bot, "is_ready", lambda: False)
    monkeypatch.setattr(public.database, "fetchone", lambda _query: (1,))
    monkeypatch.setattr(public, "list_vip_payment_gateways_with_token", lambda: _async_return([]))

    checks = await public._status_checks()
    assert checks["mercado_pago"]["ok"] is False
    assert checks["discord"]["ok"] is False


def test_status_page_handles_nan_latency(monkeypatch):
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-secret")
    app.include_router(public.router)
    client = TestClient(app)

    class _FakeBot:
        latency = float("nan")
        guilds = []
        user = None

        @staticmethod
        def is_ready():
            return False

    monkeypatch.setattr(public, "bot", _FakeBot())
    monkeypatch.setattr(public.database, "fetchone", lambda _query: (1,))
    monkeypatch.setattr(public, "list_vip_payment_gateways_with_token", lambda: _async_return([]))

    response = client.get("/status")
    assert response.status_code == 200
