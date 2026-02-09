import hmac
import hashlib

from app.payments import vip_checkout


def test_webhook_signature_requires_secret_by_default(monkeypatch):
    monkeypatch.setattr(vip_checkout.config, "MP_WEBHOOK_SECRET", "")
    monkeypatch.setattr(vip_checkout.config, "MP_ALLOW_UNSIGNED_WEBHOOKS", False)
    assert vip_checkout.webhook_signature_valid({}, b"{}") is False


def test_webhook_signature_can_be_opened_for_local_dev(monkeypatch):
    monkeypatch.setattr(vip_checkout.config, "MP_WEBHOOK_SECRET", "")
    monkeypatch.setattr(vip_checkout.config, "MP_ALLOW_UNSIGNED_WEBHOOKS", True)
    assert vip_checkout.webhook_signature_valid({}, b"{}") is True


def test_webhook_signature_accepts_direct_secret_header(monkeypatch):
    monkeypatch.setattr(vip_checkout.config, "MP_WEBHOOK_SECRET", "abc123")
    monkeypatch.setattr(vip_checkout.config, "MP_ALLOW_UNSIGNED_WEBHOOKS", False)
    headers = {"x-webhook-secret": "abc123"}
    assert vip_checkout.webhook_signature_valid(headers, b"payload") is True


def test_webhook_signature_accepts_hmac_signature(monkeypatch):
    secret = "topsecret"
    body = b"{\"id\":1}"
    monkeypatch.setattr(vip_checkout.config, "MP_WEBHOOK_SECRET", secret)
    monkeypatch.setattr(vip_checkout.config, "MP_ALLOW_UNSIGNED_WEBHOOKS", False)
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    headers = {"x-signature": f"v1={digest}"}
    assert vip_checkout.webhook_signature_valid(headers, body) is True

