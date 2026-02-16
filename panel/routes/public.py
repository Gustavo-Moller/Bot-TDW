import logging
import sqlite3
import math
from datetime import datetime, timezone

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse

import config
from app.bot_instance import bot
from app.utils import user_tag
from db import database
from db.repositories import xp as xp_repo
from db.repositories import list_vip_payment_gateways_with_token
from panel.dependencies import templates, template_context

router = APIRouter()
logger = logging.getLogger("panel.public")


async def _status_checks() -> dict:
    checks: dict[str, dict[str, str | bool]] = {
        "database": {"ok": False, "message": "Nao validado"},
        "mercado_pago": {"ok": False, "message": "Nao configurado"},
        "discord": {"ok": False, "message": "Nao conectado"},
    }

    try:
        database.fetchone("SELECT 1")
        checks["database"] = {"ok": True, "message": "Conexao de banco validada"}
    except (sqlite3.Error, RuntimeError, Exception) as exc:
        checks["database"] = {"ok": False, "message": f"Falha no banco: {exc}"}

    mp_access_token = str(getattr(config, "MP_ACCESS_TOKEN", "") or "").strip()
    mp_webhook_secret = str(getattr(config, "MP_WEBHOOK_SECRET", "") or "").strip()
    mp_webhook_url = str(getattr(config, "MP_WEBHOOK_URL", "") or "").strip()
    has_global = bool(mp_access_token and mp_webhook_secret and mp_webhook_url)
    gateways = await list_vip_payment_gateways_with_token()
    has_per_guild = bool(gateways)
    if has_global and has_per_guild:
        checks["mercado_pago"] = {
            "ok": True,
            "message": f"Credenciais globais + {len(gateways)} servidor(es) com token local",
        }
    elif has_global:
        checks["mercado_pago"] = {"ok": True, "message": "Webhook e credenciais globais configurados"}
    elif has_per_guild:
        checks["mercado_pago"] = {
            "ok": True,
            "message": f"{len(gateways)} servidor(es) com token local configurado",
        }
    else:
        checks["mercado_pago"] = {
            "ok": False,
            "message": "Configure credenciais MP globais ou por servidor na aba VIP",
        }

    if bot.is_ready():
        checks["discord"] = {"ok": True, "message": "Bot conectado ao gateway"}
    else:
        checks["discord"] = {"ok": False, "message": "Bot ainda nao pronto"}

    return checks


@router.get("/status", response_class=HTMLResponse)
async def status_page(request: Request):
    raw_latency = float(getattr(bot, "latency", 0.0) or 0.0)
    latency_ms = round(raw_latency * 1000) if math.isfinite(raw_latency) and raw_latency > 0 else 0
    guild_count = len(bot.guilds)
    member_count = sum(int(getattr(g, "member_count", 0) or 0) for g in bot.guilds)

    uptime_str = "-"
    if hasattr(bot, "start_time"):
        start_time = getattr(bot, "start_time")
        if start_time:
            now = datetime.now(timezone.utc)
            try:
                delta = now - start_time
                days = delta.days
                hours, remainder = divmod(delta.seconds, 3600)
                minutes, _ = divmod(remainder, 60)
                uptime_str = f"{days}d {hours}h {minutes}m" if days > 0 else f"{hours}h {minutes}m"
            except Exception:
                uptime_str = "-"

    checks = await _status_checks()
    return templates.TemplateResponse(
        "status.html",
        template_context(
            request,
            bot_user=bot.user,
            latency=latency_ms,
            guilds=guild_count,
            members=member_count,
            uptime=uptime_str,
            checks=checks,
        ),
    )


@router.get("/api/status/checks", response_class=JSONResponse)
async def status_checks_api(_request: Request):
    return JSONResponse({"ok": True, "checks": await _status_checks()})


@router.get("/leaderboard/{guild_id}", response_class=HTMLResponse)
async def leaderboard_page(request: Request, guild_id: int):
    guild = bot.get_guild(guild_id)
    if not guild:
        try:
            guild = await bot.fetch_guild(guild_id)
        except Exception:
            return HTMLResponse("Servidor nao encontrado ou bot nao esta nele.", status_code=404)

    top_data = await xp_repo.get_top_xp(guild_id, limit=50)
    leaderboard = []
    for index, (user_id, total_xp) in enumerate(top_data, start=1):
        user = guild.get_member(user_id) or bot.get_user(user_id)
        if not user:
            try:
                user = await bot.fetch_user(user_id)
            except Exception:
                user = None

        name = user.display_name if user else f"Usuario {user_id}"
        avatar = (
            user.display_avatar.url
            if user
            else "https://cdn.discordapp.com/embed/avatars/0.png"
        )
        username = user_tag(user) if user else "Desconhecido"
        level = int((int(total_xp) ** 0.5) / 5) if int(total_xp) > 0 else 0
        leaderboard.append(
            {
                "rank": index,
                "name": name,
                "username": username,
                "avatar": avatar,
                "xp": int(total_xp),
                "level": level,
            }
        )

    return templates.TemplateResponse(
        "leaderboard.html",
        template_context(request, guild=guild, leaderboard=leaderboard),
    )
