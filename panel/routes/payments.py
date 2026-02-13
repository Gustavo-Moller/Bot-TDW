import json
import logging
import asyncio
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

import config
from app.bot_instance import bot
from app.payments import mercadopago, vip_checkout
from db import repositories
from panel.dependencies import run_in_bot_loop_safe

router = APIRouter()
logger = logging.getLogger("panel.payments")


def _retry_backoff_seconds(attempts: int) -> int:
    base = 5 * (2 ** max(0, min(int(attempts), 5)))
    return max(5, min(base, 300))


@router.post("/webhooks/mercadopago", response_class=JSONResponse)
async def webhook_mercadopago(request: Request):
    body = await request.body()
    try:
        payload = json.loads(body.decode("utf-8", errors="replace") or "{}")
    except json.JSONDecodeError:
        return JSONResponse({"ok": False, "error": "invalid payload"}, status_code=400)

    event = mercadopago.extract_payment_from_webhook(payload)
    payment_id = str(event.get("payment_id") or "").strip()
    if not payment_id:
        return JSONResponse({"ok": True, "ignored": "missing_payment_id"})

    row = await repositories.get_vip_payment_by_mp_payment_id(payment_id)
    candidate_secrets: list[str] = [str(getattr(config, "MP_WEBHOOK_SECRET", "") or "").strip()]
    for secret in await repositories.list_vip_payment_webhook_secrets():
        candidate_secrets.append(str(secret or "").strip())
    if row is not None:
        gateway = await repositories.resolve_vip_payment_gateway(int(row.get("guild_id") or 0))
        candidate_secrets.append(str(gateway.get("webhook_secret") or "").strip())
    candidate_secrets = [s for s in dict.fromkeys(candidate_secrets) if s]
    if candidate_secrets:
        valid_sig = any(
            vip_checkout.webhook_signature_valid(
                dict(request.headers),
                body,
                webhook_secret=secret,
            )
            for secret in candidate_secrets
        )
        if not valid_sig:
            return JSONResponse({"ok": False, "error": "invalid signature"}, status_code=401)
    elif not bool(getattr(config, "MP_ALLOW_UNSIGNED_WEBHOOKS", False)):
        return JSONResponse({"ok": False, "error": "invalid signature"}, status_code=401)

    event_id = await repositories.create_vip_webhook_event(
        payment_id=payment_id,
        external_reference=str(event.get("external_reference") or "").strip(),
        event_type=str(event.get("event_type") or "").strip(),
        payload=payload,
    )

    try:
        payment_data = None
        last_error: Exception | None = None
        access_token_candidates: list[str] = []
        if row is not None:
            gateway = await repositories.resolve_vip_payment_gateway(int(row.get("guild_id") or 0))
            access_token_candidates.append(str(gateway.get("access_token") or "").strip())
        access_token_candidates.append(str(getattr(config, "MP_ACCESS_TOKEN", "") or "").strip())
        for gateway_item in await repositories.list_vip_payment_gateways_with_token():
            access_token_candidates.append(str(gateway_item.get("access_token") or "").strip())
        access_token_candidates = [t for t in dict.fromkeys(access_token_candidates) if t]

        for token in access_token_candidates:
            for _ in range(2):
                try:
                    payment_data = await asyncio.to_thread(
                        mercadopago.get_payment,
                        payment_id,
                        access_token=token,
                    )
                    last_error = None
                    break
                except mercadopago.MercadoPagoError as exc:
                    last_error = exc
                    await asyncio.sleep(0.35)
            if payment_data is not None:
                break
        if payment_data is None:
            assert last_error is not None
            raise last_error
    except mercadopago.MercadoPagoError as exc:
        logger.warning("mp.webhook.fetch_error payment_id=%s error=%s", payment_id, str(exc))
        retry_at = time.time() + _retry_backoff_seconds(1)
        await repositories.mark_vip_webhook_event_retry(
            int(event_id),
            error=str(exc),
            retry_at=retry_at,
        )
        return JSONResponse({"ok": True, "queued": True, "reason": "fetch_error"}, status_code=202)

    external_reference = str(payment_data.get("external_reference") or "").strip()
    row = await repositories.get_vip_payment_by_mp_payment_id(payment_id)
    if row is None and external_reference:
        row = await repositories.get_vip_payment_by_external_reference(external_reference)
    if row is None:
        await repositories.mark_vip_webhook_event_processed(int(event_id))
        return JSONResponse({"ok": True, "ignored": "payment_not_tracked"})

    updates = {"mp_payment_id": str(payment_data.get("id") or payment_id)}
    if external_reference and not str(row.get("mp_external_reference") or "").strip():
        updates["mp_external_reference"] = external_reference
    row = await repositories.update_vip_payment(int(row["id"]), updates)
    status = mercadopago.map_mp_status(payment_data.get("status"), payment_data.get("status_detail"))
    guild = bot.get_guild(int(row.get("guild_id") or 0))
    if guild is None:
        await repositories.update_vip_payment(int(row["id"]), {"status": status})
        await repositories.mark_vip_webhook_event_processed(int(event_id))
        return JSONResponse({"ok": True, "status": status, "guild_online": False})

    result, loop_err = await run_in_bot_loop_safe(
        vip_checkout.apply_status_effects(guild, row, new_status=status, source="webhook")
    )
    if loop_err:
        logger.warning("mp.webhook.loop_error payment_id=%s error=%s", payment_id, loop_err)
        retry_at = time.time() + _retry_backoff_seconds(1)
        await repositories.mark_vip_webhook_event_retry(
            int(event_id),
            error=str(loop_err),
            retry_at=retry_at,
        )
        return JSONResponse({"ok": True, "queued": True, "reason": "loop_error"}, status_code=202)
    await repositories.mark_vip_webhook_event_processed(int(event_id))
    return JSONResponse({"ok": True, "status": status, "result": result or {}})
