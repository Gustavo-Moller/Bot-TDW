import json
import logging
import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import config
from app.bot_instance import bot
from app.payments import mercadopago, vip_checkout
from db import repositories
from panel.dependencies import run_in_bot_loop_safe

router = APIRouter()
logger = logging.getLogger("panel.payments")


@router.post("/webhooks/mercadopago", response_class=JSONResponse)
async def webhook_mercadopago(request: Request):
    body = await request.body()
    if not vip_checkout.webhook_signature_valid(dict(request.headers), body):
        return JSONResponse({"ok": False, "error": "invalid signature"}, status_code=401)
    try:
        payload = json.loads(body.decode("utf-8", errors="replace") or "{}")
    except json.JSONDecodeError:
        return JSONResponse({"ok": False, "error": "invalid payload"}, status_code=400)

    event = mercadopago.extract_payment_from_webhook(payload)
    payment_id = str(event.get("payment_id") or "").strip()
    if not payment_id:
        return JSONResponse({"ok": True, "ignored": "missing_payment_id"})

    try:
        payment_data = await asyncio.to_thread(
            mercadopago.get_payment,
            payment_id,
            access_token=str(getattr(config, "MP_ACCESS_TOKEN", "") or "").strip(),
        )
    except mercadopago.MercadoPagoError as exc:
        logger.warning("mp.webhook.fetch_error payment_id=%s error=%s", payment_id, str(exc))
        return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    external_reference = str(payment_data.get("external_reference") or "").strip()
    row = await repositories.get_vip_payment_by_mp_payment_id(payment_id)
    if row is None and external_reference:
        row = await repositories.get_vip_payment_by_external_reference(external_reference)
    if row is None:
        return JSONResponse({"ok": True, "ignored": "payment_not_tracked"})

    updates = {"mp_payment_id": str(payment_data.get("id") or payment_id)}
    if external_reference and not str(row.get("mp_external_reference") or "").strip():
        updates["mp_external_reference"] = external_reference
    row = await repositories.update_vip_payment(int(row["id"]), updates)
    status = mercadopago.map_mp_status(payment_data.get("status"), payment_data.get("status_detail"))
    guild = bot.get_guild(int(row.get("guild_id") or 0))
    if guild is None:
        await repositories.update_vip_payment(int(row["id"]), {"status": status})
        return JSONResponse({"ok": True, "status": status, "guild_online": False})

    result, loop_err = await run_in_bot_loop_safe(
        vip_checkout.apply_status_effects(guild, row, new_status=status, source="webhook")
    )
    if loop_err:
        logger.warning("mp.webhook.loop_error payment_id=%s error=%s", payment_id, loop_err)
        return JSONResponse({"ok": False, "error": str(loop_err)}, status_code=500)
    return JSONResponse({"ok": True, "status": status, "result": result or {}})
