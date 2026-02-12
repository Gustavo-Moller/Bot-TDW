from panel.routes import public


def test_status_checks_marks_mercado_pago_ok_when_fully_configured(monkeypatch):
    monkeypatch.setattr(public.config, "MP_ACCESS_TOKEN", "token")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_SECRET", "secret")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_URL", "https://example.com/webhook")
    monkeypatch.setattr(public.bot, "is_ready", lambda: True)
    monkeypatch.setattr(public.database, "fetchone", lambda _query: (1,))

    checks = public._status_checks()
    assert checks["database"]["ok"] is True
    assert checks["mercado_pago"]["ok"] is True
    assert checks["discord"]["ok"] is True


def test_status_checks_marks_mercado_pago_attention_when_missing(monkeypatch):
    monkeypatch.setattr(public.config, "MP_ACCESS_TOKEN", "")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_SECRET", "")
    monkeypatch.setattr(public.config, "MP_WEBHOOK_URL", "")
    monkeypatch.setattr(public.bot, "is_ready", lambda: False)
    monkeypatch.setattr(public.database, "fetchone", lambda _query: (1,))

    checks = public._status_checks()
    assert checks["mercado_pago"]["ok"] is False
    assert checks["discord"]["ok"] is False
