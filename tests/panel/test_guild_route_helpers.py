from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
import asyncio

import panel.routes.guild as guild_routes

from panel.routes.guild import (
    _normalize_section,
    _run_post_save_actions,
    _send_embed_to_channel,
    _send_insta_verification_message,
    _should_auto_send_insta_verification_form,
    _should_auto_send_support_form,
    _wants_json_response,
)
from panel.routes.guild_helpers import _parse_int_field


def test_normalize_section_defaults_to_basico_when_missing():
    assert _normalize_section("") == "sec-basico"
    assert _normalize_section(None) == "sec-basico"


def test_normalize_section_alias_kept():
    assert _normalize_section("basico") == "sec-basico"
    assert _normalize_section("canais") == "sec-canais"


def test_wants_json_response_for_fetch_header():
    app = FastAPI()

    @app.get("/probe")
    async def probe(request: Request):
        return {"ok": _wants_json_response(request)}

    client = TestClient(app)
    response = client.get("/probe", headers={"x-requested-with": "fetch"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_wants_json_response_for_accept_header():
    app = FastAPI()

    @app.get("/probe")
    async def probe(request: Request):
        return {"ok": _wants_json_response(request)}

    client = TestClient(app)
    response = client.get("/probe", headers={"accept": "application/json"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_parse_int_field_absent_does_not_error():
    class _Form:
        @staticmethod
        def get(_name):
            return None

    errors = []
    value = _parse_int_field(_Form(), "xp_message_points", 0, 1000, errors)
    assert value is None
    assert errors == []


def test_parse_int_field_invalid_still_errors():
    class _Form:
        @staticmethod
        def get(_name):
            return "abc"

    errors = []
    value = _parse_int_field(_Form(), "xp_message_points", 0, 1000, errors)
    assert value is None
    assert errors


def test_should_auto_send_support_form_when_support_text_changes():
    class _Cfg:
        support_form_channel_id = 10
        support_types = ["Denuncia|Desc"]
        support_embed_text = "A"
        support_embed_image_url = "https://img"
        support_business_hours_start = "13:00"
        support_business_hours_end = "23:00"

    updates = {"support_embed_text": "B"}
    assert _should_auto_send_support_form(_Cfg(), updates) is True


def test_should_auto_send_support_form_ignores_unrelated_changes():
    class _Cfg:
        support_form_channel_id = 10
        support_types = ["Denuncia|Desc"]
        support_embed_text = "A"
        support_embed_image_url = "https://img"
        support_business_hours_start = "13:00"
        support_business_hours_end = "23:00"

    updates = {"prefix": "!"}
    assert _should_auto_send_support_form(_Cfg(), updates) is False


def test_should_auto_send_insta_verification_when_embed_changes():
    class _Cfg:
        insta_verification_form_channel_id = 20
        insta_verification_embed_text = "A"
        insta_verification_embed_image_url = "https://img"
        insta_verification_staff_role_ids = [1]

    updates = {"insta_verification_embed_text": "B"}
    assert _should_auto_send_insta_verification_form(_Cfg(), updates) is True


def test_should_auto_send_insta_verification_ignores_unrelated_changes():
    class _Cfg:
        insta_verification_form_channel_id = 20
        insta_verification_embed_text = "A"
        insta_verification_embed_image_url = "https://img"
        insta_verification_staff_role_ids = [1]

    updates = {"prefix": "!"}
    assert _should_auto_send_insta_verification_form(_Cfg(), updates) is False


def test_run_post_save_actions_manual_support_does_not_trigger_verification(monkeypatch):
    calls = []

    async def _fake_send_support(*_args, **_kwargs):
        calls.append("support")
        return None

    async def _fake_send_verification(*_args, **_kwargs):
        calls.append("verification")
        return None

    monkeypatch.setattr(guild_routes, "_send_support_form_message", _fake_send_support)
    monkeypatch.setattr(guild_routes, "_send_insta_verification_message", _fake_send_verification)
    monkeypatch.setattr(guild_routes, "_should_auto_send_support_form", lambda *_: True)
    monkeypatch.setattr(guild_routes, "_should_auto_send_insta_verification_form", lambda *_: True)

    class _Form:
        data = {"send_support_form": "1"}

        @classmethod
        def get(cls, name, default=None):
            return cls.data.get(name, default)

    class _Cfg:
        pass

    form_data = {"support_form_channel_id": 100, "insta_verification_form_channel_id": 200}
    err = asyncio.run(
        _run_post_save_actions(
            form=_Form,
            guild=object(),
            form_data=form_data,
            previous_config=_Cfg(),
            config_obj=_Cfg(),
        )
    )
    assert err is None
    assert calls == ["support"]


def test_run_post_save_actions_manual_verification_does_not_trigger_support(monkeypatch):
    calls = []

    async def _fake_send_support(*_args, **_kwargs):
        calls.append("support")
        return None

    async def _fake_send_verification(*_args, **_kwargs):
        calls.append("verification")
        return None

    monkeypatch.setattr(guild_routes, "_send_support_form_message", _fake_send_support)
    monkeypatch.setattr(guild_routes, "_send_insta_verification_message", _fake_send_verification)
    monkeypatch.setattr(guild_routes, "_should_auto_send_support_form", lambda *_: True)
    monkeypatch.setattr(guild_routes, "_should_auto_send_insta_verification_form", lambda *_: True)

    class _Form:
        data = {"send_insta_verification": "1"}

        @classmethod
        def get(cls, name, default=None):
            return cls.data.get(name, default)

    class _Cfg:
        pass

    form_data = {"support_form_channel_id": 100, "insta_verification_form_channel_id": 200}
    err = asyncio.run(
        _run_post_save_actions(
            form=_Form,
            guild=object(),
            form_data=form_data,
            previous_config=_Cfg(),
            config_obj=_Cfg(),
        )
    )
    assert err is None
    assert calls == ["verification"]


def test_run_post_save_actions_regular_save_can_auto_send_both(monkeypatch):
    calls = []

    async def _fake_send_support(*_args, **_kwargs):
        calls.append("support")
        return None

    async def _fake_send_verification(*_args, **_kwargs):
        calls.append("verification")
        return None

    monkeypatch.setattr(guild_routes, "_send_support_form_message", _fake_send_support)
    monkeypatch.setattr(guild_routes, "_send_insta_verification_message", _fake_send_verification)
    monkeypatch.setattr(guild_routes, "_should_auto_send_support_form", lambda *_: True)
    monkeypatch.setattr(guild_routes, "_should_auto_send_insta_verification_form", lambda *_: True)

    class _Form:
        @staticmethod
        def get(_name, default=None):
            return default

    class _Cfg:
        pass

    form_data = {"support_form_channel_id": 100, "insta_verification_form_channel_id": 200}
    err = asyncio.run(
        _run_post_save_actions(
            form=_Form,
            guild=object(),
            form_data=form_data,
            previous_config=_Cfg(),
            config_obj=_Cfg(),
        )
    )
    assert err is None
    assert calls == ["support", "verification"]


def test_send_insta_verification_message_uses_accented_title(monkeypatch):
    captured = {}

    async def _fake_send_embed_to_channel(*, embed, **_kwargs):
        captured["title"] = embed.title
        return None

    monkeypatch.setattr(guild_routes, "_send_embed_to_channel", _fake_send_embed_to_channel)

    class _Guild:
        id = 1

    class _Cfg:
        insta_verification_embed_text = ""
        insta_verification_embed_color = "#5865f2"
        insta_verification_embed_image_url = ""

    err = asyncio.run(_send_insta_verification_message(_Guild(), 123, _Cfg()))
    assert err is None
    assert captured["title"] == "Verificação"


def test_send_embed_to_channel_upsert_edits_latest_and_deletes_duplicates(monkeypatch):
    class _Component:
        def __init__(self, custom_id):
            self.custom_id = custom_id

    class _Row:
        def __init__(self, custom_id):
            self.children = [_Component(custom_id)]

    class _Msg:
        def __init__(self, idx):
            self.author = type("A", (), {"id": 999})()
            self.embeds = [type("E", (), {"title": "Suporte"})()]
            self.components = [_Row("support_ticket_select_type")]
            self.edited = False
            self.deleted = False
            self.idx = idx

        async def edit(self, **_kwargs):
            self.edited = True

        async def delete(self):
            self.deleted = True

    class _Channel:
        def __init__(self):
            self.sent = 0
            self._msgs = [_Msg(1), _Msg(2)]

        async def history(self, limit=80):  # noqa: ARG002
            for msg in self._msgs:
                yield msg

        async def send(self, **_kwargs):  # noqa: ARG002
            self.sent += 1

    class _FakeTextChannel:
        pass

    class _Guild:
        me = type("M", (), {"id": 999})()

        def __init__(self, channel):
            self._channel = channel
            self.icon = None

        def get_channel(self, _channel_id):
            return self._channel

    async def _direct_run(coro):
        await coro
        return None, None

    monkeypatch.setattr(guild_routes.discord, "TextChannel", _FakeTextChannel)
    monkeypatch.setattr(guild_routes, "run_in_bot_loop_safe", _direct_run)

    channel = _Channel()
    channel.__class__ = type("TextChannelFake", (_FakeTextChannel, _Channel), {})
    guild = _Guild(channel)

    err = asyncio.run(
        _send_embed_to_channel(
            guild=guild,
            channel_id=1,
            embed=guild_routes.discord.Embed(title="Suporte", description="x"),
            image_path="",
            image_url="",
            view=None,
            upsert_custom_id="support_ticket_select_type",
            upsert_title="Suporte",
            missing_channel_message="missing",
            invalid_channel_message="invalid",
            forbidden_message="forbidden",
            failure_prefix="fail",
        )
    )
    assert err is None
    assert channel._msgs[0].edited is True
    assert channel._msgs[1].deleted is True
    assert channel.sent == 0


def test_send_embed_to_channel_upsert_sends_new_when_not_found(monkeypatch):
    class _Row:
        def __init__(self):
            self.children = []

    class _Msg:
        def __init__(self):
            self.author = type("A", (), {"id": 999})()
            self.embeds = [type("E", (), {"title": "Outra"})()]
            self.components = [_Row()]

    class _Channel:
        def __init__(self):
            self.sent = 0
            self._msgs = [_Msg()]

        async def history(self, limit=80):  # noqa: ARG002
            for msg in self._msgs:
                yield msg

        async def send(self, **_kwargs):  # noqa: ARG002
            self.sent += 1

    class _FakeTextChannel:
        pass

    class _Guild:
        me = type("M", (), {"id": 999})()

        def __init__(self, channel):
            self._channel = channel
            self.icon = None

        def get_channel(self, _channel_id):
            return self._channel

    async def _direct_run(coro):
        await coro
        return None, None

    monkeypatch.setattr(guild_routes.discord, "TextChannel", _FakeTextChannel)
    monkeypatch.setattr(guild_routes, "run_in_bot_loop_safe", _direct_run)

    channel = _Channel()
    channel.__class__ = type("TextChannelFake2", (_FakeTextChannel, _Channel), {})
    guild = _Guild(channel)

    err = asyncio.run(
        _send_embed_to_channel(
            guild=guild,
            channel_id=1,
            embed=guild_routes.discord.Embed(title="Suporte", description="x"),
            image_path="",
            image_url="",
            view=None,
            upsert_custom_id="support_ticket_select_type",
            upsert_title="Suporte",
            missing_channel_message="missing",
            invalid_channel_message="invalid",
            forbidden_message="forbidden",
            failure_prefix="fail",
        )
    )
    assert err is None
    assert channel.sent == 1
