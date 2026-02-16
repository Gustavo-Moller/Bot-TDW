import discord
import logging

import config
from app.bot_instance import bot

logger = logging.getLogger("panel.helpers")

MODULE_OPTIONS = [
    {"id": "moderation", "label": "Moderacao"},
    {"id": "welcome", "label": "Boas-vindas"},
    {"id": "logs", "label": "Logs"},
    {"id": "utilities", "label": "Utilitarios"},
]
ALLOWED_MODULES = [option["id"] for option in MODULE_OPTIONS]


def _build_command_catalog() -> list[dict]:
    commands = []
    for cmd in bot.tree.walk_commands():
        commands.append(
            {
                "name": cmd.name,
                "description": getattr(cmd, "description", "") or "",
            }
        )
    commands.sort(key=lambda c: c["name"])
    return commands


_COMMAND_CATALOG = _build_command_catalog()


def list_commands() -> list[dict]:
    global _COMMAND_CATALOG
    if not _COMMAND_CATALOG:
        try:
            import app.commands  # noqa: F401
        except Exception as exc:
            logger.debug("list_commands import app.commands falhou: %s", exc)
        _COMMAND_CATALOG = _build_command_catalog()
    return list(_COMMAND_CATALOG)


def parse_selected_commands(values, allowed_commands: list[dict]) -> list[str]:
    allowed = {str(cmd.get("name") or "").strip().lower() for cmd in allowed_commands}
    selected = []
    seen = set()
    for value in values or []:
        name = str(value).strip().lower()
        if not name or name not in allowed or name in seen:
            continue
        seen.add(name)
        selected.append(name)
    return selected


def parse_optional_int(raw):
    text = _strip_text(raw)
    if text in {"", "0"}:
        return 0, None
    if not _is_digit_text(text):
        return None, "valor invalido"
    return int(text), None


def parse_limited_int(raw, minimum: int, maximum: int):
    text = _strip_text(raw)
    if not _is_digit_text(text):
        return None, "valor invalido"
    value = int(text)
    if value < minimum or value > maximum:
        return None, f"valor fora do limite {minimum}-{maximum}"
    return value, None


def parse_limited_float(raw, minimum: float, maximum: float):
    if raw is None:
        return None, "valor invalido"
    text = str(raw).strip().replace(",", ".")
    if text in {"", "0"}:
        value = 0.0
    else:
        try:
            value = float(text)
        except ValueError:
            return None, "valor invalido"
    if value < minimum or value > maximum:
        return None, f"valor fora do limite {minimum}-{maximum}"
    return value, None


def parse_time_hhmm(raw: str, default_value: str):
    text = _strip_text(raw)
    if not text:
        return default_value, None
    parts = text.split(":")
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        return None, "formato invalido (use HH:MM)"
    hour = int(parts[0])
    minute = int(parts[1])
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return None, "horario invalido"
    return f"{hour:02d}:{minute:02d}", None


def _parse_guild_channel_id(
    guild: discord.Guild, raw, label: str, channel_type, invalid_label: str
):
    value, err = parse_optional_int(raw)
    if err:
        return None, f"{label}: {err}"
    if value == 0:
        return 0, None
    channel = guild.get_channel(value)
    if not isinstance(channel, channel_type):
        return None, f"{label}: {invalid_label}"
    return value, None


def parse_channel_id(guild: discord.Guild, raw, label: str):
    return _parse_guild_channel_id(guild, raw, label, discord.TextChannel, "canal invalido")


def parse_category_id(guild: discord.Guild, raw, label: str):
    return _parse_guild_channel_id(
        guild, raw, label, discord.CategoryChannel, "categoria invalida"
    )


def parse_role_id(guild: discord.Guild, raw, label: str):
    value, err = parse_optional_int(raw)
    if err:
        return None, f"{label}: {err}"
    if value == 0:
        return 0, None
    role = guild.get_role(value)
    if role is None:
        return None, f"{label}: cargo invalido"
    return value, None


def parse_valid_role_ids(guild: discord.Guild, values) -> list[int]:
    ids = []
    seen = set()
    for rid in values or []:
        raw = _strip_text(rid)
        if not _is_digit_text(raw):
            logger.debug("parse_valid_role_ids invalid digit=%s", raw)
            continue
        role_id = int(raw)
        role = guild.get_role(role_id)
        if role:
            if role_id in seen:
                continue
            seen.add(role_id)
            ids.append(role_id)
        else:
            logger.debug("parse_valid_role_ids role_not_in_cache role_id=%s", role_id)
            if role_id not in seen:
                seen.add(role_id)
                ids.append(role_id)
    return ids


def parse_csv_ids(raw) -> list[int]:
    text = _strip_text(raw)
    if not text:
        return []
    parts = text.replace("\n", ",").split(",")
    ids = []
    seen = set()
    for part in parts:
        value = _strip_text(part)
        if not _is_digit_text(value):
            continue
        parsed = int(value)
        if parsed in seen:
            continue
        seen.add(parsed)
        ids.append(parsed)
    return ids


def parse_domain_list(raw) -> list[str]:
    text = _strip_text(raw)
    if not text:
        return []
    items = text.replace(",", "\n").splitlines()
    domains = []
    seen = set()
    for item in items:
        domain = str(item or "").strip().lower()
        if domain.startswith("http://"):
            domain = domain[7:]
        elif domain.startswith("https://"):
            domain = domain[8:]
        domain = domain.strip().strip("/")
        if "/" in domain:
            domain = domain.split("/", 1)[0].strip()
        if domain.startswith("www."):
            domain = domain[4:]
        if not domain or "." not in domain:
            continue
        if domain in seen:
            continue
        seen.add(domain)
        domains.append(domain)
    return domains


def parse_emoji_ids(values, allowed_ids: set[int]) -> list[int]:
    result = []
    seen = set()
    for value in values or []:
        raw = _strip_text(value)
        if not _is_digit_text(raw):
            continue
        emoji_id = int(raw)
        if emoji_id not in allowed_ids or emoji_id in seen:
            continue
        seen.add(emoji_id)
        result.append(emoji_id)
    return result


def parse_enabled_modules(values, allowed: list[str]) -> list[str]:
    selected = []
    allowed_set = set(allowed)
    seen = set()
    for value in values or []:
        name = str(value).strip()
        if name in allowed_set and name not in seen:
            seen.add(name)
            selected.append(name)
    return selected


def parse_digit_emoji_map(raw):
    text = _strip_text(raw)
    if not text:
        return {}, None
    text = text.replace("\r", "")
    invalid = []
    mapping = {}
    for part in text.replace("\n", ",").split(","):
        token = part.strip()
        if not token:
            continue
        if "=" in token:
            key, value = token.split("=", 1)
        elif ":" in token:
            key, value = token.split(":", 1)
        else:
            invalid.append(token)
            continue
        digit = key.strip()
        emoji_id = value.strip()
        if digit.isdigit() and len(digit) == 1 and emoji_id.isdigit():
            mapping[digit] = emoji_id
        else:
            invalid.append(token)
    if invalid:
        return mapping, "formato invalido (use 0=emoji_id)"
    return mapping, None


def build_emoji_catalog(guild: discord.Guild) -> list[dict]:
    emojis = sorted(guild.emojis, key=lambda e: e.name.lower())
    return [
        {
            "id": int(emoji.id),
            "name": emoji.name,
            "url": str(emoji.url),
            "animated": bool(emoji.animated),
        }
        for emoji in emojis
    ]


def build_emoji_previews(guild: discord.Guild, emoji_ids) -> list[dict]:
    previews = []
    emojis_by_id = {int(emoji.id): emoji for emoji in guild.emojis}
    for emoji_id in parse_emoji_ids(emoji_ids, set(emojis_by_id.keys())):
        emoji = emojis_by_id.get(emoji_id)
        if emoji:
            previews.append(
                {
                    "id": emoji_id,
                    "name": emoji.name,
                    "url": str(emoji.url),
                    "exists": True,
                }
            )
            continue
        url = f"https://cdn.discordapp.com/emojis/{emoji_id}.png?size=64&quality=lossless"
        previews.append(
            {
                "id": emoji_id,
                "name": str(emoji_id),
                "url": url,
                "exists": False,
            }
        )
    return previews


def prioritize_selected_emojis(catalog: list[dict], selected_ids) -> list[dict]:
    selected = {int(value) for value in (selected_ids or []) if str(value).isdigit()}
    if not selected:
        return catalog
    chosen = [emoji for emoji in catalog if int(emoji["id"]) in selected]
    others = [emoji for emoji in catalog if int(emoji["id"]) not in selected]
    return chosen + others


def template_context(request, **extra):
    session = getattr(request, "session", {}) or {}
    provider = str(session.get("oauth_provider") or "").strip().lower()
    oauth_user = session.get("oauth_user") or {}
    username = str(
        oauth_user.get("username")
        or oauth_user.get("name")
        or oauth_user.get("global_name")
        or "UsuÃ¡rio"
    ).strip()
    avatar = str(oauth_user.get("avatar") or "").strip()
    user_id = str(oauth_user.get("id") or "").strip()
    avatar_url = ""
    if avatar:
        if avatar.startswith("http://") or avatar.startswith("https://"):
            avatar_url = avatar
        elif provider == "discord" and user_id:
            ext = "gif" if avatar.startswith("a_") else "png"
            avatar_url = f"https://cdn.discordapp.com/avatars/{user_id}/{avatar}.{ext}?size=128"
    context = {
        "request": request,
        "config": config,
        "csp_nonce": str(getattr(getattr(request, "state", object()), "csp_nonce", "") or ""),
        "is_portal_admin": _resolve_is_portal_admin(request),
        "user": {
            "id": user_id,
            "username": username or "UsuÃ¡rio",
            "avatar": avatar_url,
        },
    }
    context.update(extra)
    return context


def _strip_text(raw) -> str:
    return "" if raw is None else str(raw).strip()


def _is_digit_text(text: str) -> bool:
    return text.isdigit()


def _resolve_is_portal_admin(request) -> bool:
    """Best-effort lookup to keep sidebar nav consistent across all routes."""
    try:
        from panel.dependencies import _is_portal_admin

        return bool(_is_portal_admin(request))
    except Exception:
        return False



