import discord

from app.bot_instance import bot


def can_view_audit_log(guild: discord.Guild) -> bool:
    me = guild.me or (bot.user and guild.get_member(bot.user.id))
    return bool(me and me.guild_permissions.view_audit_log)
