import asyncio
from types import SimpleNamespace

from app.commands.support_tickets import _fetch_thread_members_safe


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

