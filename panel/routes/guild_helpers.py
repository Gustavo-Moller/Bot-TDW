# Helper functions extracted from guild.py
import discord
import logging
from typing import Optional
from panel.helpers import (
    parse_channel_id,
    parse_category_id,
    parse_role_id,
    parse_limited_int,
    parse_limited_float,
)

logger = logging.getLogger("panel.guild.helpers")

def _parse_channel_field(guild, form, name: str, errors: list[str]):
    if form.get(name) is None:
        return None
    value, err = parse_channel_id(guild, form.get(name), name)
    if err:
        errors.append(err)
    return value

def _parse_category_field(guild, form, name: str, errors: list[str]):
    if form.get(name) is None:
        return None
    value, err = parse_category_id(guild, form.get(name), name)
    if err:
        errors.append(err)
    return value

def _parse_role_field(guild, form, name: str, errors: list[str]):
    raw_val = form.get(name)
    if raw_val is None:
        return None
    value, err = parse_role_id(guild, raw_val, name)
    logger.debug("parse_role_field name=%s value=%s err=%s", name, value, err)
    if err:
        errors.append(err)
    return value

def _parse_int_field(form, name: str, minimum: int, maximum: int, errors: list[str]):
    raw = form.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    value, err = parse_limited_int(raw, minimum, maximum)
    if err:
        errors.append(f"{name}: {err}")
    return value

def _parse_float_field(form, name: str, minimum: float, maximum: float, errors: list[str]):
    raw = form.get(name)
    if raw is None or str(raw).strip() == "":
        return None
    value, err = parse_limited_float(raw, minimum, maximum)
    if err:
        errors.append(f"{name}: {err}")
    return value

def _parse_channel_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_channel_field(guild, form, name, errors) for name in names}

def _parse_category_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_category_field(guild, form, name, errors) for name in names}

def _parse_role_fields(guild, form, names: list[str], errors: list[str]) -> dict:
    return {name: _parse_role_field(guild, form, name, errors) for name in names}

def _parse_int_fields(
    form, fields: list[tuple[str, int, int]], errors: list[str]
) -> dict:
    return {
        name: _parse_int_field(form, name, minimum, maximum, errors)
        for name, minimum, maximum in fields
    }

def _parse_float_fields(
    form, fields: list[tuple[str, float, float]], errors: list[str]
) -> dict:
    return {
        name: _parse_float_field(form, name, minimum, maximum, errors)
        for name, minimum, maximum in fields
    }


def _fix_mojibake(text: str) -> str:
    if not text:
        return text
    if "Ã" in text or "Â" in text:
        try:
            return text.encode("latin1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            return text
    return text

def _coerce_embed_text(value: str | None, fallback: str) -> str:
    text = str(value or "").strip()
    fallback = str(fallback or "").strip()
    text = _fix_mojibake(text)
    fallback = _fix_mojibake(fallback)
    return text or fallback

def _coerce_embed_image_url(value: str | None) -> str:
    return str(value or "").strip()

def _default_rules_text() -> str:
    return (
        "Seja bem vindo \u00e0 NECTAR.\n"
        "Somos a maior comunidade independente brasileira.\n"
        "Para manter uma rela\u00e7\u00e3o saud\u00e1vel, siga as regras.\n\n"
        "Regras de comportamento:\n"
        "`01` Respeite os Termos de Servi\u00e7o do Discord;\n"
        "`02` Respeite as Diretrizes da Comunidade;\n"
        "`03` Respeite todos os membros do servidor;\n"
        "`04` N\u00e3o pratique nenhum tipo de divulga\u00e7\u00e3o;\n"
        "`05` N\u00e3o compartilhe qualquer conte\u00fado adulto;\n"
        "`06` Use o bom senso ao interpretar as regras;\n"
        "`07` N\u00e3o organize, promova ou participe de qualquer tipo de comportamento ilegal.\n\n"
        "Regras para canais de texto:\n"
        "`08` N\u00e3o envie nenhum tipo de spam;\n"
        "`09` Evite marcar os admins e moderadores;\n"
        "`10` Qualquer discrimina\u00e7\u00e3o resultar\u00e1 em ban;\n"
        "`11` N\u00e3o pratique nenhum tipo de com\u00e9rcio.\n\n"
        "Regras para canais de voz:\n"
        "`12` Utilize-os para conversar e fazer amizades;\n"
        "`13` N\u00e3o compartilhe conte\u00fado adulto em live;\n"
        "`14` Evite qualquer polui\u00e7\u00e3o sonora;\n"
        "`15` N\u00e3o utilize modificadores de voz;\n"
        "`16` N\u00e3o incentive ou participe de brigas;\n"
        "`17` Proibido qualquer tipo de uso de drogas ou bebidas alco\u00f3licas."
    )

def _default_booster_text() -> str:
    return (
        "Seja Booster\n"
        "Vantagens:\n"
        "`01` Cargo destacado no servidor: <@&1413153520869314662>;\n"
        "`02` Enviar imagens no #chat-geral;\n"
        "`03` Permissao de entrar nas call's da categoria: Family;\n"
        "`04` Cargo adicional de <@&1467562591764353127> e com o banner tambem!"
    )

def _default_influencer_text() -> str:
    return (
        "Seja Influencer\n"
        "Requisitos:\n"
        "`01` Possuir mais de 1000 seguidores;\n"
        "`02` Divulgar o servidor (bio, stories, conteudos);\n"
        "`03` Comparecer no servidor frequentemente;\n"
        "`04` Postagens semanais na categoria social do servidor;\n"
        "`05` Link do servidor na bio por tempo indeterminado;\n"
        "`06` Tres stories divulgando o servidor por mes.\n"
        "Beneficios:\n"
        "`01` Tag <@&1466908375274098719> destacada na lateral;\n"
        "`02` Influenciador destaque ganha vip <@&1419799440700604517>;\n"
        "`03` Divulgacao fixa no #influencers;\n"
        "`04` Permissao de imagens no chat geral;\n"
        "`05` Permissao para divulgar suas redes sociais.\n"
        "`06` Permissao de entrar nas call's de categoria: Family.\n"
        "`07` Cargos de <@&1419379665474162719> e <@&1467571915634774016> fixos."
    )

def _default_notifications_text() -> str:
    return (
        "NCT - Notificacoes\n"
        "Quer ficar por dentro das nossas novidades?\n"
        "Evite mencoes excessivas e fique ligado!\n\n"
        "Como ser notificado?\n"
        "Clique no botao abaixo e fique esperto para novas marcacoes."
    )

def _build_rules_embed(guild_config=None) -> discord.Embed:
    description = _coerce_embed_text(
        getattr(guild_config, "rules_embed_text", ""),
        _default_rules_text(),
    )
    embed = discord.Embed(
        title="Regras",
        description=description,
        color=discord.Color.yellow(),
    )
    return embed

def _build_booster_embed(guild_config=None) -> discord.Embed:
    description = _coerce_embed_text(
        getattr(guild_config, "booster_embed_text", ""),
        _default_booster_text(),
    )
    embed = discord.Embed(
        title="Seja Booster",
        description=description,
        color=discord.Color.gold(),
    )
    return embed

def _build_influencer_embed(guild_config=None) -> discord.Embed:
    description = _coerce_embed_text(
        getattr(guild_config, "influencer_embed_text", ""),
        _default_influencer_text(),
    )
    embed = discord.Embed(
        title="Seja Influencer",
        description=description,
        color=discord.Color.orange(),
    )
    return embed

def _build_notifications_embed(guild_config=None) -> discord.Embed:
    description = _coerce_embed_text(
        getattr(guild_config, "notifications_embed_text", ""),
        _default_notifications_text(),
    )
    embed = discord.Embed(
        title="NCT - Notificacoes",
        description=description,
        color=discord.Color.yellow(),
    )
    return embed
