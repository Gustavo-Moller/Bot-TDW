import secrets
import urllib.parse

import discord
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.status import HTTP_303_SEE_OTHER

import config
from app.bot_instance import bot
from db import database
from db.repositories import (
    get_guild_config,
    get_vip_payment_settings,
    resolve_vip_payment_gateway,
    update_guild_config,
    set_tenant_owner_sync,
    get_tenant_owner_sync,
    list_tenant_staff_ids_sync,
    grant_tenant_staff_sync,
    revoke_tenant_staff_sync,
)
from panel.auth import require_login
from panel.dependencies import (
    _ensure_csrf_token,
    _get_guild_or_error,
    _normalize_embed_color,
    _safe_text,
    _get_logged_discord_user_id,
    _is_portal_admin,
    _is_root_super_admin,
    templates,
    template_context,
)
from panel.spa import has_spa_build, react_server_path

router = APIRouter()


def _clamp_step(value: object) -> int:
    try:
        step = int(value)
    except (TypeError, ValueError):
        return 1
    return max(1, min(4, step))


def _parse_channel_id(guild: discord.Guild, raw: object) -> int:
    text = str(raw or "").strip()
    if not text.isdigit():
        return 0
    channel_id = int(text)
    return channel_id if guild.get_channel(channel_id) else 0


def _parse_role_ids(guild: discord.Guild, raw_values: list[object]) -> list[int]:
    role_ids: list[int] = []
    seen: set[int] = set()
    for raw in raw_values:
        text = str(raw or "").strip()
        if not text.isdigit():
            continue
        role_id = int(text)
        if role_id in seen:
            continue
        if guild.get_role(role_id) is None:
            continue
        seen.add(role_id)
        role_ids.append(role_id)
    return role_ids


def _parse_discord_user_id(raw: object) -> int:
    value = str(raw or "").strip()
    if value.startswith("<@") and value.endswith(">"):
        value = value.strip("<@!>")
    if not value.isdigit():
        return 0
    user_id = int(value)
    return user_id if user_id > 0 else 0


def _merge_enabled_modules(
    current: list[str] | None,
    *,
    enable_support: bool,
    enable_verification: bool,
    enable_xp: bool,
) -> list[str]:
    modules = {str(name).strip().lower() for name in (current or []) if str(name).strip()}
    toggles = {
        "support": bool(enable_support),
        "instagram_verification": bool(enable_verification),
        "xp": bool(enable_xp),
    }
    for module_name, enabled in toggles.items():
        if enabled:
            modules.add(module_name)
        else:
            modules.discard(module_name)
    if not modules:
        modules = {"moderation", "welcome", "logs", "utilities"}
    return sorted(modules)


def _step4_redirect(guild_id: int, msg: str = "", err: str = "") -> RedirectResponse:
    params = {"step": "4"}
    if msg:
        params["staff_msg"] = msg
    if err:
        params["staff_err"] = err
    query = urllib.parse.urlencode(params)
    return RedirectResponse(
        f"/onboarding/{int(guild_id)}?{query}",
        status_code=HTTP_303_SEE_OTHER,
    )


def _check_result(ok: bool, message: str) -> dict[str, str | bool]:
    return {"ok": bool(ok), "message": str(message)}


def _channel_send_permissions_ok(channel: object) -> bool:
    if channel is None:
        return False
    me = getattr(channel.guild, "me", None)
    if me is None and bot.user is not None:
        me = channel.guild.get_member(bot.user.id)
    if me is None:
        return False
    perms = channel.permissions_for(me)
    return bool(getattr(perms, "view_channel", False)) and bool(
        getattr(perms, "send_messages", False)
    )


async def _build_deploy_checks(
    guild: discord.Guild, config_obj: object
) -> dict[str, dict[str, str | bool]]:
    checks: dict[str, dict[str, str | bool]] = {}

    try:
        database.fetchone("SELECT 1")
        checks["database"] = _check_result(True, "Conexao com banco validada.")
    except Exception as exc:
        checks["database"] = _check_result(False, f"Falha no banco: {exc}")

    mp_gateway = await resolve_vip_payment_gateway(int(guild.id))
    mp_access_token = str(mp_gateway.get("access_token") or "").strip()
    mp_webhook_secret = str(mp_gateway.get("webhook_secret") or "").strip()
    mp_webhook_url = str(mp_gateway.get("webhook_url") or "").strip()
    mp_env = str(getattr(config, "MP_ENV", "") or "").strip().lower()
    has_mp_env = bool(mp_access_token and mp_webhook_secret and mp_webhook_url)
    if has_mp_env:
        source = "guild" if str(mp_gateway.get("source") or "") == "guild" else "global"
        checks["mp_env"] = _check_result(
            True, f"Credenciais MP configuradas ({mp_env or 'sem ambiente'} | origem: {source})."
        )
    else:
        checks["mp_env"] = _check_result(
            False,
            "Configure credenciais MP na guild (aba VIP) ou no ambiente global.",
        )

    mp_settings = await get_vip_payment_settings(int(guild.id))
    mp_enabled = bool(mp_settings.get("mp_enabled"))
    mp_channel_id = int(mp_settings.get("vip_purchase_channel_id") or 0)
    if not mp_enabled:
        checks["mp_guild"] = _check_result(False, "Mercado Pago da guild esta desativado.")
    elif mp_channel_id <= 0:
        checks["mp_guild"] = _check_result(False, "Canal de compra VIP nao definido.")
    elif guild.get_channel(mp_channel_id) is None:
        checks["mp_guild"] = _check_result(False, "Canal de compra VIP nao existe na guild.")
    else:
        checks["mp_guild"] = _check_result(True, "Configuracao de compra VIP valida.")

    support_form_channel_id = int(getattr(config_obj, "support_form_channel_id", 0) or 0)
    support_form_channel = guild.get_channel(support_form_channel_id)
    if _channel_send_permissions_ok(support_form_channel):
        checks["support_form_permission"] = _check_result(
            True, "Bot pode enviar no canal de formulario de suporte."
        )
    else:
        checks["support_form_permission"] = _check_result(
            False, "Bot sem permissao para enviar no canal de suporte (ou canal nao definido)."
        )

    verification_form_channel_id = int(
        getattr(config_obj, "insta_verification_form_channel_id", 0) or 0
    )
    verification_form_channel = guild.get_channel(verification_form_channel_id)
    if _channel_send_permissions_ok(verification_form_channel):
        checks["verification_form_permission"] = _check_result(
            True, "Bot pode enviar no canal de formulario de verificacao."
        )
    else:
        checks["verification_form_permission"] = _check_result(
            False, "Bot sem permissao para enviar no canal de verificacao (ou canal nao definido)."
        )

    tenant_owner_id = int(get_tenant_owner_sync(guild.id) or 0)
    if tenant_owner_id > 0:
        checks["tenant_owner"] = _check_result(
            True, f"Licenca vinculada ao owner {tenant_owner_id}."
        )
    else:
        checks["tenant_owner"] = _check_result(
            False, "Owner da licenca nao definido para esta guild."
        )

    return checks


@router.get("/onboarding/{guild_id}", response_class=HTMLResponse)
async def onboarding_page(request: Request, guild_id: int, step: int = 1):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    _ensure_csrf_token(request)
    config_obj = await get_guild_config(guild.id)
    channels = sorted(guild.text_channels, key=lambda c: c.position)
    roles = sorted(
        [role for role in guild.roles if not role.is_default()],
        key=lambda r: r.position,
        reverse=True,
    )
    current_step = _clamp_step(step)
    tenant_owner_id = int(get_tenant_owner_sync(guild.id) or 0)
    tenant_staff_ids = list_tenant_staff_ids_sync(guild.id)
    staff_message = str(request.query_params.get("staff_msg") or "").strip()
    staff_error = str(request.query_params.get("staff_err") or "").strip()

    return templates.TemplateResponse(
        "onboarding.html",
        template_context(
            request,
            guild=guild,
            current=config_obj,
            channels=channels,
            roles=roles,
            step=current_step,
            csrf_token=request.session.get("csrf_token"),
            tenant_owner_id=tenant_owner_id,
            tenant_staff_ids=tenant_staff_ids,
            staff_message=staff_message,
            staff_error=staff_error,
        ),
    )


@router.post("/onboarding/{guild_id}/step/{step}", response_class=HTMLResponse)
async def onboarding_submit(request: Request, guild_id: int, step: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    form = await request.form()
    csrf_token = str(request.session.get("csrf_token") or "")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return RedirectResponse(
            f"/onboarding/{guild.id}?step={_clamp_step(step)}&error=csrf",
            status_code=HTTP_303_SEE_OTHER,
        )

    current_step = _clamp_step(step)
    config_obj = await get_guild_config(guild.id)
    updates: dict[str, object] = {}

    if current_step == 1:
        updates = {
            "log_channel_id": _parse_channel_id(guild, form.get("log_channel_id")),
            "support_form_channel_id": _parse_channel_id(
                guild, form.get("support_form_channel_id")
            ),
            "support_ticket_channel_id": _parse_channel_id(
                guild, form.get("support_ticket_channel_id")
            ),
            "support_ticket_log_channel_id": _parse_channel_id(
                guild, form.get("support_ticket_log_channel_id")
            ),
            "insta_verification_form_channel_id": _parse_channel_id(
                guild, form.get("insta_verification_form_channel_id")
            ),
            "insta_verification_ticket_channel_id": _parse_channel_id(
                guild, form.get("insta_verification_ticket_channel_id")
            ),
            "insta_verification_log_channel_id": _parse_channel_id(
                guild, form.get("insta_verification_log_channel_id")
            ),
        }
    elif current_step == 2:
        updates = {
            "prefix": _safe_text(form.get("prefix"), 8, str(config_obj.prefix or "!")),
            "default_embed_color": _normalize_embed_color(
                str(form.get("default_embed_color") or "")
            )
            or str(getattr(config_obj, "default_embed_color", "#5865f2") or "#5865f2"),
            "support_staff_role_ids": _parse_role_ids(
                guild, list(form.getlist("support_staff_role_ids"))
            ),
            "insta_verification_staff_role_ids": _parse_role_ids(
                guild, list(form.getlist("insta_verification_staff_role_ids"))
            ),
        }
    elif current_step == 3:
        updates = {
            "enabled_modules": _merge_enabled_modules(
                list(getattr(config_obj, "enabled_modules", []) or []),
                enable_support=bool(form.get("enable_support")),
                enable_verification=bool(form.get("enable_verification")),
                enable_xp=bool(form.get("enable_xp")),
            ),
            "xp_enabled": bool(form.get("enable_xp")),
        }
    else:
        logged_user_id = _get_logged_discord_user_id(request)
        if logged_user_id > 0:
            set_tenant_owner_sync(guild.id, logged_user_id)

    if updates:
        config_obj = await update_guild_config(guild.id, updates)

    if current_step == 4:
        from panel.routes import guild as guild_routes

        send_support = bool(form.get("publish_support"))
        send_verification = bool(form.get("publish_verification"))
        if send_support:
            await guild_routes._send_support_form_message(
                guild, int(getattr(config_obj, "support_form_channel_id", 0) or 0), config_obj
            )
        if send_verification:
            await guild_routes._send_insta_verification_message(
                guild,
                int(getattr(config_obj, "insta_verification_form_channel_id", 0) or 0),
                config_obj,
            )
        return RedirectResponse(
            react_server_path(guild.id, "sec-suporte")
            if has_spa_build()
            else f"/guild/{guild.id}?saved=1&tab=sec-suporte",
            status_code=HTTP_303_SEE_OTHER,
        )

    return RedirectResponse(
        f"/onboarding/{guild.id}?step={current_step + 1}",
        status_code=HTTP_303_SEE_OTHER,
    )


@router.post("/onboarding/{guild_id}/staff/grant", response_class=HTMLResponse)
async def onboarding_staff_grant(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    form = await request.form()
    csrf_token = str(request.session.get("csrf_token") or "")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _step4_redirect(guild.id, err="Sessao expirada.")

    logged_user_id = _get_logged_discord_user_id(request)
    if logged_user_id <= 0:
        return _step4_redirect(guild.id, err="Usuario Discord invalido.")

    owner_id = int(get_tenant_owner_sync(guild.id) or 0)
    if owner_id <= 0:
        set_tenant_owner_sync(guild.id, logged_user_id)
        owner_id = logged_user_id

    if not (
        logged_user_id == owner_id
        or _is_portal_admin(request)
        or _is_root_super_admin(request)
    ):
        return _step4_redirect(guild.id, err="Apenas o owner pode delegar staff.")

    target_user_id = _parse_discord_user_id(form.get("discord_user_id"))
    if target_user_id <= 0:
        return _step4_redirect(guild.id, err="ID Discord invalido.")
    if target_user_id == owner_id:
        return _step4_redirect(guild.id, err="Owner nao precisa de delegacao.")

    grant_tenant_staff_sync(guild.id, target_user_id)
    return _step4_redirect(guild.id, msg=f"Staff {target_user_id} adicionada.")


@router.post("/onboarding/{guild_id}/staff/revoke", response_class=HTMLResponse)
async def onboarding_staff_revoke(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    form = await request.form()
    csrf_token = str(request.session.get("csrf_token") or "")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _step4_redirect(guild.id, err="Sessao expirada.")

    logged_user_id = _get_logged_discord_user_id(request)
    owner_id = int(get_tenant_owner_sync(guild.id) or 0)
    if not (
        (logged_user_id > 0 and logged_user_id == owner_id)
        or _is_portal_admin(request)
        or _is_root_super_admin(request)
    ):
        return _step4_redirect(guild.id, err="Apenas o owner pode revogar staff.")

    target_user_id = _parse_discord_user_id(form.get("discord_user_id"))
    if target_user_id <= 0:
        return _step4_redirect(guild.id, err="ID Discord invalido.")

    revoke_tenant_staff_sync(guild.id, target_user_id)
    return _step4_redirect(guild.id, msg=f"Staff {target_user_id} removida.")


@router.get("/onboarding/{guild_id}/checklist", response_class=HTMLResponse)
async def onboarding_checklist_page(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return redirect
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return err

    config_obj = await get_guild_config(guild.id)
    checks = await _build_deploy_checks(guild, config_obj)
    ok_total = sum(1 for item in checks.values() if bool(item.get("ok")))
    total = len(checks)
    fail_total = max(0, total - ok_total)

    return templates.TemplateResponse(
        "onboarding_checklist.html",
        template_context(
            request,
            guild=guild,
            checks=checks,
            ok_total=ok_total,
            fail_total=fail_total,
            total=total,
        ),
    )


@router.get("/api/onboarding/{guild_id}/checklist", response_class=JSONResponse)
async def onboarding_checklist_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    guild, err = _get_guild_or_error(request, guild_id)
    if err:
        return JSONResponse({"ok": False, "error": "Guild indisponivel."}, status_code=404)

    config_obj = await get_guild_config(guild.id)
    checks = await _build_deploy_checks(guild, config_obj)
    ok_total = sum(1 for item in checks.values() if bool(item.get("ok")))
    total = len(checks)
    fail_total = max(0, total - ok_total)
    return JSONResponse(
        {
            "ok": True,
            "guild_id": int(guild.id),
            "summary": {"total": total, "ok": ok_total, "fail": fail_total},
            "checks": checks,
        }
    )
