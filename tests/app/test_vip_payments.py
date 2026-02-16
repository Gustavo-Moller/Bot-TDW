import asyncio
from types import SimpleNamespace

from app.payments import mercadopago, vip_checkout


class _FakeGuild:
    def __init__(self, guild_id: int):
        self.id = guild_id


class _FakeRole:
    def __init__(self, role_id: int, name: str, position: int):
        self.id = role_id
        self.name = name
        self.position = position


class _FakeGuildForCheckout(_FakeGuild):
    def __init__(self, guild_id: int, roles: list[_FakeRole]):
        super().__init__(guild_id)
        self.name = "Guild Test"
        self._roles = {int(role.id): role for role in roles}

    def get_role(self, role_id: int):
        return self._roles.get(int(role_id))


class _FakePermissions:
    def __init__(self, administrator: bool):
        self.administrator = bool(administrator)


class _FakeMember:
    def __init__(self, user_id: int, roles: list[_FakeRole], is_admin: bool):
        self.id = user_id
        self.roles = roles
        self.guild_permissions = _FakePermissions(is_admin)


def test_map_mp_status():
    assert mercadopago.map_mp_status("approved") == "approved"
    assert mercadopago.map_mp_status("pending") == "pending"
    assert mercadopago.map_mp_status("cancelled") == "cancelled"
    assert mercadopago.map_mp_status("rejected", "refunded") == "refunded"
    assert mercadopago.map_mp_status("rejected", "charged_back") == "charged_back"


def test_validate_checkout_inputs():
    assert vip_checkout.validate_checkout_inputs(
        payer_name="Fulano da Silva",
        payer_email="fulano@email.com",
        payer_document="12345678901",
        payer_phone="62999999999",
    ) is None
    assert vip_checkout.validate_checkout_inputs(
        payer_name="ab",
        payer_email="x@email.com",
        payer_document="12345678901",
        payer_phone="62999999999",
    ) == "Nome completo inválido."


def test_apply_status_effects_is_idempotent_for_final_status(monkeypatch):
    row = {
        "id": 10,
        "guild_id": 1,
        "user_id": 99,
        "vip_role_id": 777,
        "amount_brl": 10.0,
        "status": "approved",
    }
    guild = _FakeGuild(1)
    called = {"update": 0}

    async def _update(*_args, **_kwargs):
        called["update"] += 1
        return row

    monkeypatch.setattr(vip_checkout.repositories, "update_vip_payment", _update)

    result = asyncio.run(vip_checkout.apply_status_effects(guild, row, new_status="approved", source="test"))
    assert result["ok"] is True
    assert result["idempotent"] is True
    assert called["update"] == 0


def test_apply_status_effects_refunded_calls_revoke(monkeypatch):
    row = {
        "id": 11,
        "guild_id": 1,
        "user_id": 88,
        "vip_role_id": 700,
        "amount_brl": 30.0,
        "status": "approved",
        "mp_payment_id": "abc",
    }
    guild = _FakeGuild(1)
    calls = {"revoke": 0}

    async def _update(_id, updates):
        data = dict(row)
        data.update(updates)
        return data

    async def _revoke(*_args, **_kwargs):
        calls["revoke"] += 1
        return {"ok": True}

    async def _cfg(_guild_id):
        return SimpleNamespace(vip_role_ids=[700])

    async def _no_log(*_args, **_kwargs):
        return None

    monkeypatch.setattr(vip_checkout.repositories, "update_vip_payment", _update)
    monkeypatch.setattr(vip_checkout, "revoke_vip_benefits", _revoke)
    monkeypatch.setattr(vip_checkout, "get_guild_config", _cfg)
    monkeypatch.setattr(vip_checkout, "log_vip_payment_event", _no_log)

    result = asyncio.run(vip_checkout.apply_status_effects(guild, row, new_status="refunded", source="webhook"))
    assert result["ok"] is True
    assert result["status"] == "refunded"
    assert calls["revoke"] == 1


def test_expire_pending_payments_once(monkeypatch):
    guild = _FakeGuild(33)
    rows = [
        {"id": 1, "guild_id": 33, "status": "pending"},
        {"id": 2, "guild_id": 99, "status": "pending"},
    ]
    calls = {"apply": 0}

    async def _list(_ts):
        return rows

    async def _apply(_guild, _row, *, new_status, source):
        calls["apply"] += 1
        assert new_status == "expired"
        assert source == "scheduler"
        return {"ok": True}

    monkeypatch.setattr(vip_checkout.repositories, "list_expired_pending_vip_payments", _list)
    monkeypatch.setattr(vip_checkout, "apply_status_effects", _apply)

    changed = asyncio.run(vip_checkout.expire_pending_payments_once(guild, now_ts=123.0))
    assert changed == 1
    assert calls["apply"] == 1


def test_create_checkout_payment_blocks_admin(monkeypatch):
    basic_role = _FakeRole(10, "Rubi", 10)
    guild = _FakeGuildForCheckout(1, [basic_role])
    member = _FakeMember(100, [basic_role], True)

    async def _cfg(_guild_id):
        return SimpleNamespace(vip_role_ids=[10])

    monkeypatch.setattr(vip_checkout, "get_guild_config", _cfg)

    result = asyncio.run(
        vip_checkout.create_checkout_payment(
            guild=guild,
            member=member,
            vip_role_id=10,
            payer_name="Usuario Teste",
            payer_email="u@test.com",
            payer_document="12345678901",
            payer_phone="62999999999",
        )
    )
    assert result["ok"] is False
    assert "Administradores" in result["error"]


def test_create_checkout_payment_blocks_lower_vip(monkeypatch):
    low_role = _FakeRole(10, "Rubi", 10)
    high_role = _FakeRole(20, "Rolex", 20)
    guild = _FakeGuildForCheckout(1, [low_role, high_role])
    member = _FakeMember(100, [high_role], False)

    async def _cfg(_guild_id):
        return SimpleNamespace(vip_role_ids=[10, 20])

    monkeypatch.setattr(vip_checkout, "get_guild_config", _cfg)

    result = asyncio.run(
        vip_checkout.create_checkout_payment(
            guild=guild,
            member=member,
            vip_role_id=10,
            payer_name="Usuario Teste",
            payer_email="u@test.com",
            payer_document="12345678901",
            payer_phone="62999999999",
        )
    )
    assert result["ok"] is False
    assert "plano inferior" in result["error"]


def test_create_pix_payment_formats_expiration(monkeypatch):
    captured = {}

    def _fake_request(method, path, *, token, payload=None, extra_headers=None, timeout=12.0):
        captured["method"] = method
        captured["path"] = path
        captured["token"] = token
        captured["payload"] = payload or {}
        captured["extra_headers"] = extra_headers or {}
        return {
            "id": "123",
            "status": "pending",
            "external_reference": payload.get("external_reference"),
            "point_of_interaction": {"transaction_data": {}},
        }

    monkeypatch.setattr(mercadopago, "_request", _fake_request)

    mercadopago.create_pix_payment(
        access_token="token",
        amount_brl=25.0,
        description="VIP Rubi",
        payer_name="Teste Usuario",
        payer_email="test@example.com",
        payer_document="12345678901",
        payer_phone="62999999999",
        external_reference="vip-1-2-3",
        expires_at_ts=1770572149.987,
        notification_url="",
    )

    payload = captured["payload"]
    expiration = str(payload.get("date_of_expiration") or "")
    assert expiration == "2026-02-08T17:35:49.000+00:00"
    assert str(captured["extra_headers"].get("X-Idempotency-Key") or "").startswith("vip-")


def test_close_payment_context_does_not_send_public_message_when_thread_missing(monkeypatch):
    sent = {"count": 0}

    class _FakeTextChannel:
        async def send(self, *_args, **_kwargs):
            sent["count"] += 1

    class _FakeGuildNoThread:
        def get_channel(self, channel_id):
            if int(channel_id) == 222:
                return _FakeTextChannel()
            return None

        async def fetch_channel(self, _channel_id):
            return None

    row = {"source_thread_id": 111, "source_channel_id": 222}
    asyncio.run(vip_checkout.close_payment_context(_FakeGuildNoThread(), row, reason="cancelled"))
    assert sent["count"] == 0


def test_close_payment_context_fetches_and_deletes_thread_on_cancelled(monkeypatch):
    class _FakeThread:
        def __init__(self):
            self.deleted = False
            self.archived = False

        async def delete(self, **_kwargs):
            self.deleted = True

        async def edit(self, **_kwargs):
            self.archived = True

    fake_thread = _FakeThread()

    class _FakeGuildFetchesThread:
        def get_channel(self, _channel_id):
            return None

        async def fetch_channel(self, _channel_id):
            return fake_thread

    monkeypatch.setattr(vip_checkout.discord, "Thread", _FakeThread)

    row = {"source_thread_id": 333, "source_channel_id": 0}
    asyncio.run(vip_checkout.close_payment_context(_FakeGuildFetchesThread(), row, reason="cancelled"))
    assert fake_thread.deleted is True
    assert fake_thread.archived is False
