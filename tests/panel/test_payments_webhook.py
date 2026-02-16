from fastapi import FastAPI
from fastapi.testclient import TestClient

from panel.routes import payments as payments_route


def test_webhook_mercadopago_updates_tracked_payment(monkeypatch):
    app = FastAPI()
    app.include_router(payments_route.router)
    client = TestClient(app)

    class _FakeBot:
        def get_guild(self, guild_id):
            return type("Guild", (), {"id": guild_id})()

    monkeypatch.setattr(payments_route, "bot", _FakeBot())
    monkeypatch.setattr(
        payments_route.vip_checkout,
        "webhook_signature_valid",
        lambda *_args, **_kwargs: True,
    )
    monkeypatch.setattr(
        payments_route.mercadopago,
        "extract_payment_from_webhook",
        lambda payload: {"payment_id": "123", "event_type": "payment", "raw": payload},
    )
    monkeypatch.setattr(
        payments_route.mercadopago,
        "get_payment",
        lambda *_args, **_kwargs: {"id": "123", "status": "approved", "status_detail": "", "external_reference": "ref-1"},
    )
    monkeypatch.setattr(payments_route.repositories, "get_vip_payment_by_mp_payment_id", lambda *_: _async_result(None))
    monkeypatch.setattr(
        payments_route.repositories,
        "get_vip_payment_by_external_reference",
        lambda *_: _async_result({"id": 44, "guild_id": 1, "mp_external_reference": "ref-1"}),
    )
    monkeypatch.setattr(
        payments_route.repositories,
        "update_vip_payment",
        lambda *_args, **_kwargs: _async_result({"id": 44, "guild_id": 1, "mp_external_reference": "ref-1", "mp_payment_id": "123"}),
    )
    monkeypatch.setattr(
        payments_route.mercadopago,
        "map_mp_status",
        lambda *_: "approved",
    )
    monkeypatch.setattr(
        payments_route,
        "run_in_bot_loop_safe",
        lambda coro: _close_and_return(coro, ({"ok": True, "status": "approved"}, None)),
    )
    monkeypatch.setattr(payments_route.vip_checkout, "apply_status_effects", lambda *_args, **_kwargs: _async_result({"ok": True}))

    response = client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "123"}})
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert payload["status"] == "approved"


def test_webhook_mercadopago_rejects_invalid_signature(monkeypatch):
    app = FastAPI()
    app.include_router(payments_route.router)
    client = TestClient(app)
    monkeypatch.setattr(
        payments_route.vip_checkout,
        "webhook_signature_valid",
        lambda *_args, **_kwargs: False,
    )

    response = client.post("/webhooks/mercadopago", json={"type": "payment", "data": {"id": "123"}})
    assert response.status_code == 401
    assert response.json()["ok"] is False


async def _async_result(value):
    return value


async def _close_and_return(coro, value):
    try:
        coro.close()
    except Exception:
        pass
    return value
