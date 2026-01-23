import asyncio

import discord

from app.bot_instance import bot


async def _delete_messages(channel: discord.abc.GuildChannel, messages: list[discord.Message]) -> int:
    async def _delete_individual() -> int:
        deleted_local = 0
        for msg in messages:
            try:
                await msg.delete()
                deleted_local += 1
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                pass
        return deleted_local

    deleted = 0
    try:
        if hasattr(channel, "delete_messages"):
            await channel.delete_messages(messages)
            return len(messages)
        deleted += await _delete_individual()
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        deleted += await _delete_individual()
    return deleted


async def _purge_channel(channel: discord.abc.GuildChannel) -> int:
    if not hasattr(channel, "history"):
        return 0
    deleted = 0
    while True:
        messages = [msg async for msg in channel.history(limit=100)]
        if not messages:
            break
        deleted += await _delete_messages(channel, messages)
        if len(messages) < 100:
            break
        await asyncio.sleep(0.5)
    return deleted


def _can_purge_channel(
    channel: discord.abc.GuildChannel, me: discord.Member | None
) -> bool:
    if me is None:
        return False
    perms = channel.permissions_for(me)
    return perms.read_message_history and (perms.manage_messages or perms.administrator)


async def cleanup_voice_chat(guild: discord.Guild) -> int:
    me = guild.me or guild.get_member(bot.user.id if bot.user else 0)
    if me is None:
        return 0
    channels = list(guild.voice_channels) + list(guild.stage_channels)
    total_deleted = 0
    for channel in channels:
        if not _can_purge_channel(channel, me):
            continue
        total_deleted += await _purge_channel(channel)
        await asyncio.sleep(0.4)
    return total_deleted
