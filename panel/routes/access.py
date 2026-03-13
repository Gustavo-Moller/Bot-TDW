import csv
import io
import json
import logging
import secrets
import time
from starlette.status import HTTP_303_SEE_OTHER
from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse, RedirectResponse

from panel.auth import require_login
from panel.dependencies import (
    templates,
    template_context,
    _ensure_csrf_token,
    _load_access_store,
    _save_access_store,
    _get_portal_lists,
    _is_portal_admin,
    _render_login,
    _get_logged_discord_user_id,
    _is_root_super_admin,
    is_guild_visible_for_request,
)
from panel.spa import has_spa_build, spa_index_response
from db.repositories.tenancy import (
    get_tenant_owner_sync,
    grant_tenant_staff_sync,
    list_tenant_staff_ids_sync,
    revoke_tenant_staff_sync,
)

router = APIRouter()
logger = logging.getLogger("panel.access")


def _normalize_list_text(raw) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    items = []
    seen = set()
    for line in text.replace(",", "\n").splitlines():
        item = line.strip()
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        items.append(item)
    return items


def _export_access_logs_csv(logs: list[dict]):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Timestamp", "IP", "Provider", "User", "Success", "Reason"])
    for log in logs:
        writer.writerow(
            [
                log.get("ts"),
                log.get("ip"),
                log.get("provider"),
                log.get("user"),
                log.get("success"),
                log.get("reason"),
            ]
        )
    output.seek(0)
    return output


def _can_manage_tenant_staff(request: Request, guild_id: int) -> bool:
    if _is_portal_admin(request) or _is_root_super_admin(request):
        return True
    user_id = _get_logged_discord_user_id(request)
    if user_id <= 0:
        return False
    owner_id = int(get_tenant_owner_sync(guild_id) or 0)
    if owner_id <= 0:
        return is_guild_visible_for_request(request, guild_id)
    return user_id == owner_id


@router.get("/access", response_class=HTMLResponse)
async def access_dashboard(request: Request):
    if has_spa_build():
        redirect = require_login(request)
        if redirect:
            return redirect
        if not _is_portal_admin(request):
            return RedirectResponse("/servers", status_code=HTTP_303_SEE_OTHER)
        return spa_index_response()
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return redirect
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    
    _ensure_csrf_token(request)
    data = _load_access_store()
    logs = list(reversed(data.get("logs", [])))
    lifetime = data.get("lifetime") or {}
    admins = data.get("admins") or {}
    
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.access.timing",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "log_rows": len(logs),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )

    return templates.TemplateResponse(
        "access_codes.html",
        template_context(
            request,
            logs=logs,
            lifetime_discord_ids=lifetime.get("discord_ids", []),
            admin_discord_ids=admins.get("discord_ids", []),
            csrf_token=request.session.get("csrf_token"),
        ),
    )


@router.get("/api/access", response_class=JSONResponse)
async def access_dashboard_api(request: Request):
    started_at = time.perf_counter()
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _is_portal_admin(request):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)

    _ensure_csrf_token(request)
    data = _load_access_store()
    logs = list(reversed(data.get("logs", [])))
    total_ms = (time.perf_counter() - started_at) * 1000.0
    logger.info(
        json.dumps(
            {
                "event": "panel.access.api.timing",
                "request_id": str(getattr(request.state, "request_id", "") or ""),
                "log_rows": len(logs),
                "total_ms": round(total_ms, 2),
            },
            ensure_ascii=True,
        )
    )
    return JSONResponse(
        {
            "ok": True,
            "logs": logs,
            "lifetime_discord_ids": (data.get("lifetime") or {}).get("discord_ids", []),
            "admin_discord_ids": (data.get("admins") or {}).get("discord_ids", []),
            "csrf_token": str(request.session.get("csrf_token") or ""),
        }
    )


@router.post("/access/logs/clear", response_class=HTMLResponse)
async def access_logs_clear(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
    
    data = _load_access_store()
    data["logs"] = []
    _save_access_store(data)
    
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@router.get("/access/logs/export")
async def access_logs_export(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    
    data = _load_access_store()
    output = _export_access_logs_csv(data.get("logs", []))
    return StreamingResponse(
        output,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=access_logs.csv"},
    )


@router.post("/access/lifetime/save", response_class=HTMLResponse)
async def access_lifetime_save(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
        
    discord_ids = _normalize_list_text(str(form.get("lifetime_discord_ids") or "")).copy()
    
    data = _load_access_store()
    data["lifetime"] = {
        "emails": [],
        "discord_ids": discord_ids,
    }
    _save_access_store(data)
    
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@router.post("/api/access/lifetime/save", response_class=JSONResponse)
async def access_lifetime_save_api(request: Request):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _is_portal_admin(request):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)
    body = await request.json()
    csrf_token = str(request.session.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(str(body.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    discord_ids = _normalize_list_text(str(body.get("lifetime_discord_ids") or ""))
    data = _load_access_store()
    data["lifetime"] = {"emails": [], "discord_ids": discord_ids}
    _save_access_store(data)
    return JSONResponse({"ok": True})


@router.post("/access/admins/save", response_class=HTMLResponse)
async def access_admins_save(request: Request):
    redirect = require_login(request)
    if redirect:
        return redirect
    if not _is_portal_admin(request):
        return RedirectResponse("/dashboard", status_code=HTTP_303_SEE_OTHER)
    form = await request.form()
    csrf_token = request.session.get("csrf_token")
    form_token = str(form.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(form_token, csrf_token):
        return _render_login(request, "Sessao expirada. Recarregue a pagina.")
        
    discord_ids = _normalize_list_text(str(form.get("admin_discord_ids") or "")).copy()
    
    data = _load_access_store()
    data["admins"] = {
        "emails": [],
        "discord_ids": discord_ids,
    }
    _save_access_store(data)
    
    return RedirectResponse("/access", status_code=HTTP_303_SEE_OTHER)


@router.post("/api/access/admins/save", response_class=JSONResponse)
async def access_admins_save_api(request: Request):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _is_portal_admin(request):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)
    body = await request.json()
    csrf_token = str(request.session.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(str(body.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    discord_ids = _normalize_list_text(str(body.get("admin_discord_ids") or ""))
    data = _load_access_store()
    data["admins"] = {"emails": [], "discord_ids": discord_ids}
    _save_access_store(data)
    return JSONResponse({"ok": True})


@router.post("/api/access/logs/clear", response_class=JSONResponse)
async def access_logs_clear_api(request: Request):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _is_portal_admin(request):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)
    body = await request.json()
    csrf_token = str(request.session.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(str(body.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    data = _load_access_store()
    data["logs"] = []
    _save_access_store(data)
    return JSONResponse({"ok": True})


@router.get("/api/tenancy/{guild_id}/staff", response_class=JSONResponse)
async def list_tenant_staff_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _can_manage_tenant_staff(request, int(guild_id)):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)
    owner_id = int(get_tenant_owner_sync(int(guild_id)) or 0)
    staff_ids = sorted(set(list_tenant_staff_ids_sync(int(guild_id))))
    return JSONResponse(
        {
            "ok": True,
            "guild_id": int(guild_id),
            "tenant_owner_id": str(owner_id) if owner_id > 0 else "0",
            "staff_discord_ids": [str(sid) for sid in staff_ids],
        }
    )


@router.post("/api/tenancy/{guild_id}/staff/grant", response_class=JSONResponse)
async def grant_tenant_staff_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _can_manage_tenant_staff(request, int(guild_id)):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)

    body = await request.json()
    csrf_token = str(request.session.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(str(body.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    raw_user_id = str(body.get("discord_user_id") or "").strip()
    if not raw_user_id.isdigit():
        return JSONResponse({"ok": False, "error": "discord_user_id invalido."}, status_code=400)
    user_id = int(raw_user_id)
    if user_id <= 0:
        return JSONResponse({"ok": False, "error": "discord_user_id invalido."}, status_code=400)

    owner_id = int(get_tenant_owner_sync(int(guild_id)) or 0)
    if owner_id > 0 and user_id == owner_id:
        return JSONResponse({"ok": False, "error": "Owner nao precisa de delegacao."}, status_code=400)

    grant_tenant_staff_sync(int(guild_id), user_id)
    return JSONResponse({"ok": True})


@router.post("/api/tenancy/{guild_id}/staff/revoke", response_class=JSONResponse)
async def revoke_tenant_staff_api(request: Request, guild_id: int):
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _can_manage_tenant_staff(request, int(guild_id)):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)

    body = await request.json()
    csrf_token = str(request.session.get("csrf_token") or "")
    if not csrf_token or not secrets.compare_digest(str(body.get("csrf_token") or ""), csrf_token):
        return JSONResponse({"ok": False, "error": "Sessao expirada."}, status_code=400)

    raw_user_id = str(body.get("discord_user_id") or "").strip()
    if not raw_user_id.isdigit():
        return JSONResponse({"ok": False, "error": "discord_user_id invalido."}, status_code=400)
    user_id = int(raw_user_id)
    revoke_tenant_staff_sync(int(guild_id), user_id)
    return JSONResponse({"ok": True})
