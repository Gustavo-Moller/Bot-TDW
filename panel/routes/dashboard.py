import asyncio
import json
import logging
import time

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

from app.bot_instance import bot
from db.repositories import get_guild_config, get_tenant_owner_sync, get_vip_payment_settings
from panel.auth import require_login
from panel.dependencies import (
    templates,
    template_context,
    _ensure_csrf_token,
    _is_lifetime_user,
    _is_portal_admin,
    is_guild_visible_for_request,
    run_in_bot_loop_safe,
)
from panel.spa import has_spa_build

router = APIRouter()
logger = logging.getLogger("panel.dashboard")

_GUILD_CARD_STATUS_TTL_SECONDS = 20.0
_guild_card_status_cache: dict[int, tuple[float, dict]] = {}


def _asset_url(asset) -> str:
    try:
        if asset and getattr(asset, "url", None):
            return str(asset.url)
    except Exception:
        return ""
    return ""


def _guild_card(guild) -> dict:
    return {
        "id": int(getattr(guild, "id", 0) or 0),
        "name": str(getattr(guild, "name", "") or ""),
        "member_count": int(getattr(guild, "member_count", 0) or 0),
        "icon_url": _asset_url(getattr(guild, "icon", None)),
        "banner_url": _asset_url(getattr(guild, "banner", None)),
        "splash_url": _asset_url(getattr(guild, "splash", None)),
        "discovery_splash_url": _asset_url(getattr(guild, "discovery_splash", None)),
        "status_setup": "pending",
        "status_mp": "disabled",
        "status_license": "unassigned",
    }


def _list_visible_guilds(request: Request):
    guilds = sorted(bot.guilds, key=lambda g: g.name.lower())
    if _is_portal_admin(request):
        return guilds
    guilds = [g for g in guilds if is_guild_visible_for_request(request, int(g.id))]
    return guilds


def _preferred_invite_guild_id(request: Request) -> int:
    allowed = request.session.get("discord_admin_guilds")
    if not isinstance(allowed, list):
        return 0
    ids: set[int] = set()
    for value in allowed:
        try:
            guild_id = int(value)
        except (TypeError, ValueError):
            continue
        if guild_id > 0:
            ids.add(guild_id)
    if len(ids) == 1:
        return int(next(iter(ids)))
    return 0


def _setup_status(config_obj) -> str:
    channels_ok = bool(
        int(getattr(config_obj, "support_form_channel_id", 0) or 0) > 0
        and int(getattr(config_obj, "support_ticket_channel_id", 0) or 0) > 0
        and int(getattr(config_obj, "insta_verification_form_channel_id", 0) or 0) > 0
        and int(getattr(config_obj, "insta_verification_ticket_channel_id", 0) or 0) > 0
    )
    staff_ok = bool(
        list(getattr(config_obj, "support_staff_role_ids", []) or [])
        and list(getattr(config_obj, "insta_verification_staff_role_ids", []) or [])
    )
    if channels_ok and staff_ok:
        return "ready"
    if channels_ok or staff_ok:
        return "partial"
    return "pending"


async def _build_guild_card_with_status(guild) -> dict:
    card = _guild_card(guild)
    guild_id = int(card["id"])

    now = time.time()
    cached = _guild_card_status_cache.get(guild_id)
    if cached and (now - float(cached[0])) <= _GUILD_CARD_STATUS_TTL_SECONDS:
        card.update(dict(cached[1] or {}))
        return card

    config_obj, mp_settings, tenant_owner_id = await asyncio.gather(
        get_guild_config(guild_id),
        get_vip_payment_settings(guild_id),
        asyncio.to_thread(get_tenant_owner_sync, guild_id),
    )
    tenant_owner_id = int(tenant_owner_id or 0)

    card["status_setup"] = _setup_status(config_obj)
    card["status_mp"] = "enabled" if bool(mp_settings.get("mp_enabled")) else "disabled"
    card["status_license"] = "assigned" if tenant_owner_id > 0 else "unassigned"
    card["tenant_owner_id"] = tenant_owner_id
    _guild_card_status_cache[guild_id] = (
        now,
        {
            "status_setup": card["status_setup"],
            "status_mp": card["status_mp"],
            "status_license": card["status_license"],
            "tenant_owner_id": card["tenant_owner_id"],
        },
    )
    return card


@router.get("/", response_class=HTMLResponse)
async def root(request: Request):
    target = "/servers" if has_spa_build() else "/dashboard"
    return RedirectResponse(target, status_code=HTTP_303_SEE_OTHER)


@router.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    if has_spa_build():
        return RedirectResponse("/servers", status_code=HTTP_303_SEE_OTHER)
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return redirect
    _ensure_csrf_token(request)
    t0 = time.perf_counter()
    guilds = _list_visible_guilds(request)
    list_visible_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    guild_cards = await asyncio.gather(*[_build_guild_card_with_status(guild) for guild in guilds]) if guilds else []
    build_cards_ms = (time.perf_counter() - t1) * 1000.0
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.dashboard.timing",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "guild_count": len(guilds),
                "list_visible_ms": round(list_visible_ms, 2),
                "build_cards_ms": round(build_cards_ms, 2),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )

    return templates.TemplateResponse(
        "dashboard.html",
        template_context(
            request,
            guilds=guild_cards,
            lifetime=_is_lifetime_user(request),
            is_portal_admin=_is_portal_admin(request),
            preferred_invite_guild_id=_preferred_invite_guild_id(request),
            csrf_token=str(request.session.get("csrf_token") or ""),
        ),
    )


@router.get("/api/session", response_class=JSONResponse)
async def session_info(request: Request):
    user = request.session.get("oauth_user") or {}
    provider = str(request.session.get("oauth_provider") or "")
    is_authenticated = bool(request.session.get("auth") and provider and user.get("id"))
    if not is_authenticated:
        return JSONResponse(
            {
                "ok": False,
                "authenticated": False,
                "login_url": "/login",
            },
            status_code=401,
        )

    _ensure_csrf_token(request)
    return JSONResponse(
        {
            "ok": True,
            "authenticated": True,
            "provider": provider,
            "user": {
                "id": str(user.get("id") or ""),
                "name": str(user.get("name") or ""),
                "avatar": str(user.get("avatar") or ""),
                "email": str(user.get("email") or ""),
            },
            "is_portal_admin": _is_portal_admin(request),
            "is_lifetime": _is_lifetime_user(request),
            "csrf_token": str(request.session.get("csrf_token") or ""),
            "logout_url": "/logout",
        }
    )


@router.get("/api/servers", response_class=JSONResponse)
async def list_servers(request: Request):
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    t0 = time.perf_counter()
    guilds = _list_visible_guilds(request)
    list_visible_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    items = await asyncio.gather(*[_build_guild_card_with_status(guild) for guild in guilds]) if guilds else []
    build_cards_ms = (time.perf_counter() - t1) * 1000.0
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.dashboard.api_servers.timing",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "guild_count": len(guilds),
                "list_visible_ms": round(list_visible_ms, 2),
                "build_cards_ms": round(build_cards_ms, 2),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )
    return JSONResponse({"ok": True, "items": items})


@router.post("/api/guild/{guild_id}/leave", response_class=JSONResponse)
async def leave_guild(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not is_guild_visible_for_request(request, int(guild_id)):
        return JSONResponse({"ok": False, "error": "Sem permissao neste servidor."}, status_code=403)

    session_token = str(request.session.get("csrf_token") or "")
    header_token = str(request.headers.get("x-csrf-token") or "")
    if not session_token or session_token != header_token:
        return JSONResponse({"ok": False, "error": "CSRF invalido."}, status_code=403)

    guild = bot.get_guild(int(guild_id))
    if guild is None:
        return JSONResponse({"ok": False, "error": "Bot nao esta neste servidor."}, status_code=404)

    async def _leave():
        await guild.leave()
        return True

    _, err = await run_in_bot_loop_safe(_leave())
    if err:
        return JSONResponse({"ok": False, "error": str(err)}, status_code=500)
    return JSONResponse({"ok": True})
