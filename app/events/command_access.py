import discord

from app.bot_instance import bot
from app.utils import get_guild_config_for_interaction, has_command_role
from utils.permissions import is_config_admin

PUBLIC_COMMANDS = {"tempo-call", "top-xp", "perfil", "comprarvip"}
_CMD_RATE_BUCKETS: dict[tuple[int, int], list[float]] = {}
_CMD_RATE_LAST_PRUNE = 0.0
_CMD_RATE_LIMIT = 8
_CMD_RATE_WINDOW = 10.0


def apply_command_visibility() -> None:
    for command in bot.tree.walk_commands():
        command.default_permissions = None


_previous_check = bot.tree.interaction_check


def _is_public_command(command: object | None) -> bool:
    return bool(command and getattr(command, "name", None) in PUBLIC_COMMANDS)


def _is_guild_owner(interaction: discord.Interaction) -> bool:
    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        return False
    return interaction.guild.owner_id == interaction.user.id


async def _deny_permission(interaction: discord.Interaction) -> None:
    if interaction.response.is_done():
        return
    try:
        await interaction.response.send_message(
            "Sem permissao para usar este comando.", ephemeral=True
        )
    except (discord.HTTPException, discord.NotFound):
        pass


def _allow_rate_limit(interaction: discord.Interaction) -> bool:
    import time

    if interaction.guild is None or not isinstance(interaction.user, discord.Member):
        return True
    key = (interaction.guild.id, interaction.user.id)
    now = time.monotonic()
    window_start = now - _CMD_RATE_WINDOW
    bucket = [ts for ts in _CMD_RATE_BUCKETS.get(key, []) if ts >= window_start]
    if len(bucket) >= _CMD_RATE_LIMIT:
        _CMD_RATE_BUCKETS[key] = bucket
        return False
    bucket.append(now)
    _CMD_RATE_BUCKETS[key] = bucket
    global _CMD_RATE_LAST_PRUNE
    if now - _CMD_RATE_LAST_PRUNE > _CMD_RATE_WINDOW and len(_CMD_RATE_BUCKETS) > 5000:
        cutoff = now - (_CMD_RATE_WINDOW * 2)
        snapshot = dict(_CMD_RATE_BUCKETS)
        _CMD_RATE_BUCKETS.clear()
        _CMD_RATE_BUCKETS.update(
            {k: v for k, v in snapshot.items() if v and v[-1] >= cutoff}
        )
        _CMD_RATE_LAST_PRUNE = now
    return True


async def _deny_rate_limit(interaction: discord.Interaction) -> None:
    if interaction.response.is_done():
        return
    try:
        await interaction.response.send_message(
            "Muitas ações em pouco tempo. Aguarde alguns segundos.",
            ephemeral=True,
        )
    except (discord.HTTPException, discord.NotFound):
        pass


async def _interaction_check(interaction: discord.Interaction) -> bool:
    if _previous_check is not None:
        allowed = await _previous_check(interaction)
        if not allowed:
            return False
    if not _allow_rate_limit(interaction):
        await _deny_rate_limit(interaction)
        return False
    command = getattr(interaction, "command", None)
    if command is None:
        return True
    if _is_public_command(command):
        return True
    if interaction.guild is None:
        return False
    if _is_guild_owner(interaction):
        return True
    guild_config = await get_guild_config_for_interaction(interaction)
    if is_config_admin(interaction.user, guild_config):
        return True
    allowed = has_command_role(interaction.user, guild_config, command.name)
    if not allowed:
        await _deny_permission(interaction)
    return allowed


bot.tree.interaction_check = _interaction_check
