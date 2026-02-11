import asyncio
from types import SimpleNamespace
from datetime import datetime

from app.commands import support_tickets as tickets
from app.commands.support_tickets import _fetch_thread_members_safe, SupportTicketActions, SupportCloseModal


class _DummyMember:
    def __init__(self, member_id: int):
        self.id = member_id


class _ThreadCoroutineMembers:
    async def fetch_members(self):
        return [_DummyMember(10), _DummyMember(20)]


class _ThreadAsyncIterableMembers:
    class _AsyncMembers:
        def __aiter__(self):
            async def _gen():
                yield _DummyMember(30)
                yield _DummyMember(40)

            return _gen()

    def fetch_members(self):
        return self._AsyncMembers()


def test_fetch_thread_members_safe_supports_coroutine_result():
    members = asyncio.run(_fetch_thread_members_safe(_ThreadCoroutineMembers()))
    assert [m.id for m in members] == [10, 20]


def test_fetch_thread_members_safe_supports_async_iterator_result():
    members = asyncio.run(_fetch_thread_members_safe(_ThreadAsyncIterableMembers()))
    assert [m.id for m in members] == [30, 40]


def test_build_support_embed_uses_configured_hours():
    embed = tickets._build_support_embed("09:00", "18:00")
    assert "09:00 ate as 18:00" in str(embed.description or "")


def test_parse_thread_meta_reads_owner_and_claimer():
    owner_id, claimer_id, label = tickets._parse_thread_meta("s22-assumido-u11-denuncia")
    assert owner_id == 11
    assert claimer_id == 22
    assert label == "denuncia"


def test_enforce_ticket_policy_blocks_non_claimer_staff(monkeypatch):
    class _FakeThread:
        def __init__(self):
            self.name = "s22-assumido-u11-denuncia"
            self.parent = SimpleNamespace(id=123)
            self.sent = []

        async def send(self, content=None, *, embed=None, delete_after=None, allowed_mentions=None):
            self.sent.append(
                {
                    "content": content,
                    "embed": embed,
                    "delete_after": delete_after,
                    "has_allowed_mentions": bool(allowed_mentions),
                }
            )

    class _FakeAuthor:
        def __init__(self, uid):
            self.id = uid
            self.roles = [SimpleNamespace(id=999)]
            self.mention = f"<@{uid}>"

    class _FakeMessage:
        def __init__(self):
            self.guild = object()
            self.channel = _FakeThread()
            self.author = _FakeAuthor(55)
            self.deleted = False

        async def delete(self):
            self.deleted = True

    monkeypatch.setattr(tickets, "_is_support_staff", lambda member, cfg: True)
    monkeypatch.setattr(tickets.discord, "Thread", _FakeThread)
    message = _FakeMessage()
    cfg = SimpleNamespace(
        support_lock_to_claimer=True,
        support_ticket_channel_id=123,
    )
    blocked = asyncio.run(tickets.enforce_support_ticket_message_policy(message, cfg))
    assert blocked is True
    assert message.deleted is True
    assert len(message.channel.sent) == 1
    sent = message.channel.sent[0]
    assert sent["embed"] is not None
    assert "somente quem assumiu este ticket pode responder" in str(
        sent["embed"].description or ""
    )


def test_is_within_support_hours_regular_window(monkeypatch):
    class _FakeDatetime:
        @staticmethod
        def now(_tz):
            return datetime(2026, 2, 11, 10, 30)

    monkeypatch.setattr(tickets, "datetime", _FakeDatetime)
    cfg = SimpleNamespace(
        support_business_hours_start="10:00",
        support_business_hours_end="11:00",
    )
    assert tickets._is_within_support_hours(cfg) is True


def test_is_within_support_hours_overnight_window(monkeypatch):
    class _FakeDatetime:
        @staticmethod
        def now(_tz):
            return datetime(2026, 2, 11, 1, 30)

    monkeypatch.setattr(tickets, "datetime", _FakeDatetime)
    cfg = SimpleNamespace(
        support_business_hours_start="22:00",
        support_business_hours_end="03:00",
    )
    assert tickets._is_within_support_hours(cfg) is True


def test_support_modal_blocks_outside_business_hours(monkeypatch):
    async def _fake_get_guild_config(_guild_id):
        return SimpleNamespace(
            support_enforce_business_hours=True,
            support_business_hours_start="10:00",
            support_business_hours_end="11:00",
        )

    monkeypatch.setattr(tickets, "get_guild_config", _fake_get_guild_config)
    monkeypatch.setattr(tickets, "_is_within_support_hours", lambda _cfg: False)

    captured = {}

    class _Response:
        async def send_message(self, content, ephemeral=False):
            captured["content"] = content
            captured["ephemeral"] = ephemeral

    class _Interaction:
        guild = SimpleNamespace(id=123)
        response = _Response()

    async def _run():
        modal = tickets.SupportTicketModal("Suporte")
        await modal.on_submit(_Interaction())

    asyncio.run(_run())

    assert "Atendimento indisponivel agora" in captured["content"]
    assert captured["ephemeral"] is True


def test_support_close_modal_requires_reason_when_enabled():
    async def _run():
        modal_required = SupportCloseModal(
            parent_view=SupportTicketActions(),
            guild_config=SimpleNamespace(support_require_close_reason=True),
        )
        modal_optional = SupportCloseModal(
            parent_view=SupportTicketActions(),
            guild_config=SimpleNamespace(support_require_close_reason=False),
        )
        assert modal_required.reason_field.required is True
        assert modal_optional.reason_field.required is False

    asyncio.run(_run())
