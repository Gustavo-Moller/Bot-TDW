import time

import discord


invites_cache: dict[int, dict[str, int]] = {}
_invites_last_fetch: dict[int, float] = {}
vanity_uses_cache: dict[int, int] = {}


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
    return {invite.code: int(invite.uses or 0) for invite in invites}


async def _fetch_vanity_uses(guild: discord.Guild) -> int | None:
    if not getattr(guild, "vanity_url_code", None):
        return None
    try:
        invite = await guild.vanity_invite()
    except (discord.Forbidden, discord.HTTPException, AttributeError):
        return None
    return int(getattr(invite, "uses", 0) or 0)


async def warm_invites_cache(guilds: list[discord.Guild]):
    for guild in guilds:
        if _can_manage_guild(guild):
            try:
                invites = await guild.invites()
                invites_cache[guild.id] = _build_invite_cache(invites)
            except discord.Forbidden:
                invites_cache[guild.id] = {}
            vanity_uses = await _fetch_vanity_uses(guild)
            if vanity_uses is not None:
                vanity_uses_cache[guild.id] = vanity_uses
            _mark_invites_fetch(guild.id)
        else:
            invites_cache[guild.id] = {}
            vanity_uses_cache.pop(guild.id, None)


async def resolve_inviter(member: discord.Member, cooldown_seconds: int) -> discord.User | None:
    inviter, _source_label = await resolve_inviter_details(member, cooldown_seconds)
    return inviter


async def resolve_inviter_details(
    member: discord.Member, cooldown_seconds: int
) -> tuple[discord.User | None, str | None]:
    guild = member.guild
    if not _can_manage_guild(guild):
        return None, None
    if not _can_fetch_invites(guild.id, cooldown_seconds):
        return None, None
    inviter = None
    vanity_label = None
    try:
        invites = await guild.invites()
        cached = invites_cache.get(guild.id, {})
        new_cache = _build_invite_cache(invites)
        for invite in invites:
            if invite.code in cached and invite.uses > cached[invite.code]:
                inviter = invite.inviter
        invites_cache[guild.id] = new_cache

        vanity_code = str(getattr(guild, "vanity_url_code", "") or "").strip()
        if vanity_code:
            vanity_uses = await _fetch_vanity_uses(guild)
            if vanity_uses is not None:
                previous_vanity_uses = vanity_uses_cache.get(guild.id)
                vanity_uses_cache[guild.id] = vanity_uses
                if (
                    inviter is None
                    and previous_vanity_uses is not None
                    and vanity_uses > previous_vanity_uses
                ):
                    vanity_label = f"Link personalizado (discord.gg/{vanity_code})"
    except discord.Forbidden:
        inviter = None
        invites_cache[guild.id] = {}
        vanity_label = None
    _mark_invites_fetch(guild.id)
    return inviter, vanity_label


def record_invite_create(invite: discord.Invite) -> None:
    cache = _get_invite_cache(invite.guild.id)
    cache[invite.code] = invite.uses or 0


def record_invite_delete(invite: discord.Invite) -> None:
    cache = _get_invite_cache(invite.guild.id)
    cache.pop(invite.code, None)
