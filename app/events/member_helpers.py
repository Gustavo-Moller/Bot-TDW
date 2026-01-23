import time

import discord


invites_cache: dict[int, dict[str, int]] = {}
_invites_last_fetch: dict[int, float] = {}


def _can_fetch_invites(guild_id: int, cooldown_seconds: int) -> bool:
    cooldown = max(0, int(cooldown_seconds))
    if cooldown == 0:
        return True
    now = time.monotonic()
    last = _invites_last_fetch.get(guild_id, 0.0)
    return now - last >= cooldown


def _mark_invites_fetch(guild_id: int) -> None:
    _invites_last_fetch[guild_id] = time.monotonic()


def _get_invite_cache(guild_id: int) -> dict[str, int]:
    cache = invites_cache.get(guild_id)
    if cache is None:
        cache = {}
        invites_cache[guild_id] = cache
    return cache


def _can_manage_guild(guild: discord.Guild) -> bool:
    return bool(guild.me and guild.me.guild_permissions.manage_guild)


def _build_invite_cache(invites: list[discord.Invite]) -> dict[str, int]:
    return {invite.code: invite.uses for invite in invites}


async def warm_invites_cache(guilds: list[discord.Guild]):
    for guild in guilds:
        if _can_manage_guild(guild):
            try:
                invites = await guild.invites()
                invites_cache[guild.id] = _build_invite_cache(invites)
            except discord.Forbidden:
                invites_cache[guild.id] = {}
            _mark_invites_fetch(guild.id)
        else:
            invites_cache[guild.id] = {}


async def resolve_inviter(member: discord.Member, cooldown_seconds: int) -> discord.User | None:
    guild = member.guild
    if not _can_manage_guild(guild):
        return None
    if not _can_fetch_invites(guild.id, cooldown_seconds):
        return None
    inviter = None
    try:
        invites = await guild.invites()
        cached = invites_cache.get(guild.id, {})
        new_cache = _build_invite_cache(invites)
        for invite in invites:
            if invite.code in cached and invite.uses > cached[invite.code]:
                inviter = invite.inviter
        invites_cache[guild.id] = new_cache
    except discord.Forbidden:
        inviter = None
        invites_cache[guild.id] = {}
    _mark_invites_fetch(guild.id)
    return inviter


def record_invite_create(invite: discord.Invite) -> None:
    cache = _get_invite_cache(invite.guild.id)
    cache[invite.code] = invite.uses or 0


def record_invite_delete(invite: discord.Invite) -> None:
    cache = _get_invite_cache(invite.guild.id)
    cache.pop(invite.code, None)
