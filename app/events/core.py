import asyncio
import time

import discord

import config
from app import db
from app.bot_instance import bot
from app.discord_helpers import ensure_punishment_role
from app.events.member_topic import update_member_topic
from app.voice.time import seed_voice_sessions
from app.events.members import warm_invites_cache
from app.utils import set_voice_mute
from db.repositories import get_guild_config

_synced = False
_mute_task_started = False
_loop_handler_installed = False
_CASTIGO_ROLE_FALLBACK = "Castigo"
_MUTED_ROLE_FALLBACK = "mutadokkkj"


def _install_loop_exception_handler() -> None:
    global _loop_handler_installed
    if _loop_handler_installed:
        return
    loop = asyncio.get_running_loop()

    def _handler(loop, context):
        exc = context.get("exception")
        if exc and str(exc) == "Invalid Date":
            return
        message = context.get("message")
        if isinstance(message, str) and message.strip() == "Invalid Date":
            return
        loop.default_exception_handler(context)

    loop.set_exception_handler(_handler)
    _loop_handler_installed = True


async def _mute_watcher():
    await bot.wait_until_ready()
    while not bot.is_closed():
        now_ts = time.time()
        expired = await db.get_expired_mutes(now_ts)
        for guild_id, user_id, role_type in expired:
            guild = bot.get_guild(int(guild_id))
            if guild is None:
                await db.delete_mute(guild_id, user_id)
                continue
            guild_config = await get_guild_config(guild.id)
            default_castigo_id = int(getattr(config, "DEFAULT_CASTIGO_ROLE_ID", 0) or 0)
            default_muted_id = int(getattr(config, "DEFAULT_MUTED_ROLE_ID", 0) or 0)
            castigo_role_id = (
                int(getattr(guild_config, "castigo_role_id", 0) or 0) or default_castigo_id
            )
            role_castigo = await ensure_punishment_role(
                guild, _CASTIGO_ROLE_FALLBACK, castigo_role_id, "castigo"
            )
            muted_role_id = (
                int(getattr(guild_config, "muted_role_id", 0) or 0) or default_muted_id
            )
            role_mutado = await ensure_punishment_role(
                guild, _MUTED_ROLE_FALLBACK, muted_role_id, "mutado"
            )
            role = role_castigo if role_type == "castigo" else role_mutado
            member = guild.get_member(int(user_id))
            if member and role in member.roles:
                try:
                    await member.remove_roles(role, reason="Mute expirado")
                except discord.Forbidden:
                    pass
                if member.voice and member.voice.channel:
                    await set_voice_mute(member, False)
            await db.delete_mute(guild_id, user_id)
        await asyncio.sleep(max(1, config.MUTE_WATCH_INTERVAL_SECONDS))


@bot.event
async def on_ready():
    global _synced, _mute_task_started
    _install_loop_exception_handler()
    await warm_invites_cache(bot.guilds)
    if not _synced:
        from app.events.command_access import apply_command_visibility

        apply_command_visibility()
        try:
            if config.GUILD_ID:
                if config.CLEAR_GLOBAL_COMMANDS:
                    bot.tree.clear_commands(guild=None)
                    try:
                        await bot.tree.sync()
                    except discord.HTTPException as exc:
                        print(f"Falha ao limpar comandos globais: {exc}")
                guild_obj = discord.Object(id=config.GUILD_ID)
                bot.tree.copy_global_to(guild=guild_obj)
                synced = await bot.tree.sync(guild=guild_obj)
            else:
                synced = await bot.tree.sync()
        except discord.HTTPException as exc:
            print(f"Falha ao sincronizar comandos: {exc}")
        else:
            _synced = True
            if config.DEBUG:
                command_names = sorted(cmd.name for cmd in synced)
                scope = f"guild={config.GUILD_ID}" if config.GUILD_ID else "global"
                print(f"Comandos registrados ({scope}): {', '.join(command_names) or 'nenhum'}")
    for guild in bot.guilds:
        guild_config = await get_guild_config(guild.id)
        await update_member_topic(guild, guild_config=guild_config)
    await seed_voice_sessions(list(bot.guilds))
    if not _mute_task_started:
        bot.loop.create_task(_mute_watcher())
        _mute_task_started = True
    print(f"Logado como {bot.user}")
