import csv
import io
import secrets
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
)

router = APIRouter()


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


@router.get("/access", response_class=HTMLResponse)
async def access_dashboard(request: Request):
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
    redirect = require_login(request)
    if redirect:
        return JSONResponse({"ok": False, "error": "Nao autorizado."}, status_code=401)
    if not _is_portal_admin(request):
        return JSONResponse({"ok": False, "error": "Sem permissao."}, status_code=403)

    _ensure_csrf_token(request)
    data = _load_access_store()
    return JSONResponse(
        {
            "ok": True,
            "logs": list(reversed(data.get("logs", []))),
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
