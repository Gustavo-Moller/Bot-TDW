import time
import asyncio
from decimal import Decimal, InvalidOperation
from typing import Any

import discord
import config

from app.discord_helpers import LOGS_VIP, LOGS_VIP_RENEWAL, LOG_PREFIX, ensure_log_channel
from app.payments import mercadopago
from app.vip import reconcile_vip_benefits, revoke_vip_benefits
from db import repositories
from db.repositories import get_guild_config


PAYMENT_STATUS_FINAL = {"approved", "rejected", "cancelled", "expired", "refunded", "charged_back"}
PAYMENT_STATUS_LABELS_PT = {
    "pending": "Pendente",
    "approved": "Aprovado",
    "rejected": "Recusado",
    "cancelled": "Cancelado",
    "expired": "Expirado",
    "refunded": "Estornado",
    "charged_back": "Chargeback",
    "error": "Erro",
}


def payment_status_label_pt(status: str) -> str:
    key = str(status or "").strip().lower()
    return PAYMENT_STATUS_LABELS_PT.get(key, key or "Pendente")


def _safe_decimal(raw: object) -> Decimal | None:
    text = str(raw or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        dec = Decimal(text)
    except (InvalidOperation, ValueError):
        return None
    return dec


def _normalize_email(raw: object) -> str:
    return str(raw or "").strip().lower()


def _normalize_digits(raw: object) -> str:
    return "".join(ch for ch in str(raw or "") if ch.isdigit())


def _status_to_color(status: str) -> discord.Color:
    s = str(status or "").lower()
    if s == "approved":
        return discord.Color.green()
    if s in {"cancelled", "expired", "refunded", "charged_back", "rejected"}:
        return discord.Color.red()
    return discord.Color.gold()


async def _resolve_log_channel(guild: discord.Guild) -> discord.abc.Messageable | None:
    settings = await repositories.get_vip_payment_settings(guild.id)
    category_id = int(settings.get("vip_purchase_log_channel_id") or 0)
    preferred_name = f"{LOG_PREFIX}log-mercado-pago"
    legacy_name = "log-mercado-pago"
    if category_id:
        category = guild.get_channel(category_id)
        if isinstance(category, discord.CategoryChannel):
            for channel in category.channels:
                if not isinstance(channel, discord.TextChannel):
                    continue
                current_name = str(channel.name).lower()
                if current_name == preferred_name.lower():
                    return channel
                if current_name == legacy_name.lower():
                    me = guild.me
                    if me and category.permissions_for(me).manage_channels:
                        try:
                            await channel.edit(
                                name=preferred_name,
                                reason="Padronizar canal de log do Mercado Pago",
                            )
                        except (discord.Forbidden, discord.HTTPException):
                            pass
                    return channel
            me = guild.me
            if me and category.permissions_for(me).manage_channels:
                try:
                    created = await guild.create_text_channel(
                        name=preferred_name,
                        category=category,
                        reason="Canal de log do Mercado Pago",
                    )
                    return created
                except (discord.Forbidden, discord.HTTPException):
                    pass
    cfg = await get_guild_config(guild.id)
    return await ensure_log_channel(guild, LOGS_VIP_RENEWAL, guild_config=cfg)


async def _resolve_vip_renewal_log_channel(guild: discord.Guild, guild_config=None) -> discord.abc.Messageable | None:
    cfg = guild_config or await get_guild_config(guild.id)
    channel_id = int(getattr(cfg, "vip_renewal_log_channel_id", 0) or 0)
    if channel_id > 0:
        channel = guild.get_channel(channel_id)
        if channel is None:
            try:
                channel = await guild.fetch_channel(channel_id)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                channel = None
        if isinstance(channel, discord.abc.Messageable):
            return channel
    return await ensure_log_channel(guild, LOGS_VIP, guild_config=cfg)


async def _log_vip_renewal_event(
    guild: discord.Guild,
    *,
    user_id: int,
    vip_role_id: int,
    detail: str,
    source: str,
) -> None:
    cfg = await get_guild_config(guild.id)
    channel = await _resolve_vip_renewal_log_channel(guild, guild_config=cfg)
    if not channel:
        return
    embed = discord.Embed(
        title="VIP renovado/ativado",
        color=discord.Color.green(),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuario", value=f"<@{int(user_id)}> ({int(user_id)})", inline=False)
    embed.add_field(name="Cargo VIP", value=f"<@&{int(vip_role_id)}>" if int(vip_role_id) > 0 else "-", inline=True)
    embed.add_field(name="Origem", value=str(source or "-")[:100], inline=True)
    embed.add_field(name="Detalhe", value=str(detail or "-")[:1000], inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


async def log_vip_payment_event(
    guild: discord.Guild,
    *,
    title: str,
    user_id: int,
    vip_role_id: int,
    amount_brl: float,
    status: str,
    payment_id: str = "",
    detail: str = "",
) -> None:
    channel = await _resolve_log_channel(guild)
    if not channel:
        return
    embed = discord.Embed(
        title=title,
        color=_status_to_color(status),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Usuário", value=f"<@{int(user_id)}> ({int(user_id)})", inline=False)
    embed.add_field(name="VIP", value=f"<@&{int(vip_role_id)}>", inline=True)
    embed.add_field(name="Valor", value=f"R$ {float(amount_brl):.2f}", inline=True)
    embed.add_field(name="Status", value=payment_status_label_pt(status), inline=True)
    if payment_id:
        embed.add_field(name="Payment ID", value=str(payment_id), inline=False)
    if detail:
        embed.add_field(name="Detalhe", value=str(detail)[:1000], inline=False)
    try:
        await channel.send(embed=embed)
    except (discord.Forbidden, discord.NotFound, discord.HTTPException):
        return


def _build_public_payment_embed(
    *,
    member: discord.Member,
    role: discord.Role,
    amount_brl: float,
    expires_at: float | None,
    qr_bytes: bytes | None,
    status: str,
    source: str = "Mercado Pago",
):
    embed = discord.Embed(
        title="Compra VIP",
        description=f"Pagamento via {source}",
        color=_status_to_color(status),
        timestamp=discord.utils.utcnow(),
    )
    embed.add_field(name="Membro", value=member.mention, inline=True)
    embed.add_field(name="VIP", value=role.mention, inline=True)
    embed.add_field(name="Valor", value=f"R$ {float(amount_brl):.2f}", inline=True)
    if expires_at:
        embed.add_field(name="Expira cobrança", value=f"<t:{int(expires_at)}:R>", inline=True)
    embed.add_field(name="Status", value=payment_status_label_pt(status), inline=True)
    if qr_bytes:
        embed.set_image(url="attachment://pix_qr.png")
    return embed


def decode_qr_base64(raw: str) -> bytes | None:
    import base64

    value = str(raw or "").strip()
    if not value:
        return None
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1].strip()
    try:
        return base64.b64decode(value, validate=False)
    except Exception:
        return None


def validate_checkout_inputs(
    *,
    payer_name: str,
    payer_email: str,
    payer_document: str,
    payer_phone: str,
) -> str | None:
    if len(str(payer_name or "").strip()) < 3:
        return "Nome completo inválido."
    email = _normalize_email(payer_email)
    if "@" not in email or "." not in email.split("@")[-1]:
        return "E-mail inválido."
    document = _normalize_digits(payer_document)
    if len(document) not in {11, 14}:
        return "CPF/CNPJ inválido."
    phone = _normalize_digits(payer_phone)
    if len(phone) < 10:
        return "Telefone inválido."
    return None


async def get_role_price_map(guild_id: int, vip_role_ids: list[int]) -> dict[int, Decimal]:
    settings = await repositories.get_vip_payment_settings(guild_id)
    raw_map = settings.get("vip_price_map") or {}
    prices: dict[int, Decimal] = {}
    allowed = {int(rid) for rid in (vip_role_ids or []) if int(rid)}
    for role_id_txt, amount_txt in raw_map.items():
        if not str(role_id_txt).isdigit():
            continue
        role_id = int(role_id_txt)
        if role_id not in allowed:
            continue
        dec = _safe_decimal(amount_txt)
        if dec is None or dec < Decimal("0.01"):
            continue
        prices[role_id] = dec.quantize(Decimal("0.01"))
    return prices


async def create_checkout_payment(
    *,
    guild: discord.Guild,
    member: discord.Member,
    vip_role_id: int,
    payer_name: str,
    payer_email: str,
    payer_document: str,
    payer_phone: str,
    coupon: str = "",
    source_channel_id: int = 0,
    source_thread_id: int = 0,
) -> dict[str, Any]:
    cfg = await get_guild_config(guild.id)
    vip_ids = {int(role_id) for role_id in (getattr(cfg, "vip_role_ids", []) or []) if int(role_id)}
    role_id = int(vip_role_id or 0)
    if role_id not in vip_ids:
        return {"ok": False, "error": "VIP inválido para este servidor."}
    role = guild.get_role(role_id)
    if role is None:
        return {"ok": False, "error": "Cargo VIP não encontrado no servidor."}
    member_permissions = getattr(member, "guild_permissions", None)
    if bool(getattr(member_permissions, "administrator", False)):
        return {"ok": False, "error": "Administradores não podem comprar VIP."}
    current_vip_roles = [
        guild_role
        for guild_role in (getattr(member, "roles", None) or [])
        if int(getattr(guild_role, "id", 0) or 0) in vip_ids
    ]
    if current_vip_roles:
        highest_current = max(
            current_vip_roles,
            key=lambda guild_role: int(getattr(guild_role, "position", 0) or 0),
        )
        selected_position = int(getattr(role, "position", 0) or 0)
        if selected_position < int(getattr(highest_current, "position", 0) or 0):
            return {
                "ok": False,
                "error": "Você já possui um VIP superior. Não é possível comprar um plano inferior.",
            }

    settings = await repositories.get_vip_payment_settings(guild.id)
    if not bool(settings.get("mp_enabled")):
        return {"ok": False, "error": "Pagamento VIP não está habilitado no painel."}

    prices = await get_role_price_map(guild.id, list(vip_ids))
    amount = prices.get(role_id)
    if amount is None:
        return {"ok": False, "error": "Este VIP não possui preço configurado."}

    validation_error = validate_checkout_inputs(
        payer_name=payer_name,
        payer_email=payer_email,
        payer_document=payer_document,
        payer_phone=payer_phone,
    )
    if validation_error:
        return {"ok": False, "error": validation_error}

    expire_minutes = max(5, min(120, int(settings.get("vip_pix_expire_minutes") or 15)))
    now = time.time()
    expires_at = float(now + (expire_minutes * 60))
    external_reference = f"vip-{guild.id}-{member.id}-{int(now)}"
    gateway = await repositories.resolve_vip_payment_gateway(guild.id)
    access_token = str(gateway.get("access_token") or "").strip()
    notification_url = str(gateway.get("webhook_url") or "").strip()
    try:
        mp_payment = await asyncio.to_thread(
            mercadopago.create_pix_payment,
            access_token=access_token,
            amount_brl=float(amount),
            description=f"VIP {role.name} - {guild.name}",
            payer_name=payer_name,
            payer_email=payer_email,
            payer_document=payer_document,
            payer_phone=payer_phone,
            external_reference=external_reference,
            expires_at_ts=expires_at,
            notification_url=notification_url,
        )
    except mercadopago.MercadoPagoError as exc:
        await log_vip_payment_event(
            guild,
            title="Falha ao criar cobrança VIP",
            user_id=member.id,
            vip_role_id=role_id,
            amount_brl=float(amount),
            status="error",
            detail=str(exc),
        )
        return {"ok": False, "error": f"Falha no Mercado Pago: {exc}"}

    row = await repositories.create_vip_payment(
        guild_id=guild.id,
        user_id=member.id,
        vip_role_id=role_id,
        amount_brl=float(amount),
        payer_name=payer_name,
        payer_email=_normalize_email(payer_email),
        payer_document=_normalize_digits(payer_document),
        payer_phone=_normalize_digits(payer_phone),
        coupon=str(coupon or "").strip(),
        mp_payment_id=str(mp_payment.get("mp_payment_id") or ""),
        mp_external_reference=str(mp_payment.get("external_reference") or external_reference),
        qr_code_text=str(mp_payment.get("qr_code_text") or ""),
        qr_code_base64=str(mp_payment.get("qr_code_base64") or ""),
        status=mercadopago.map_mp_status(mp_payment.get("status") or "pending"),
        source_channel_id=int(source_channel_id or 0),
        source_thread_id=int(source_thread_id or 0),
        expires_at=expires_at,
    )
    await log_vip_payment_event(
        guild,
        title="Cobrança VIP criada",
        user_id=member.id,
        vip_role_id=role_id,
        amount_brl=float(amount),
        status=str(row.get("status") or "pending"),
        payment_id=str(row.get("mp_payment_id") or ""),
        detail=f"external_reference={row.get('mp_external_reference')}",
    )
    return {"ok": True, "payment": row, "role": role}


async def update_payment_status(local_payment_id: int, status: str, *, mp_payment_id: str = "", detail: str = "") -> dict | None:
    updates = {"status": str(status or "").strip().lower()}
    if mp_payment_id:
        updates["mp_payment_id"] = str(mp_payment_id)
    row = await repositories.update_vip_payment(local_payment_id, updates)
    return row


async def close_payment_context(guild: discord.Guild, row: dict, *, reason: str) -> None:
    thread_id = int(row.get("source_thread_id") or 0)
    target = None
    if thread_id:
        target = guild.get_channel(thread_id)
        if target is None:
            try:
                target = await guild.fetch_channel(thread_id)
            except (discord.Forbidden, discord.NotFound, discord.HTTPException, Exception):
                target = None
        if isinstance(target, discord.Thread):
            close_reason = str(reason or "").strip().lower()
            if close_reason in {"cancelled", "expired", "rejected"}:
                try:
                    await target.delete(reason=f"VIP checkout encerrado: {close_reason}")
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass
            else:
                try:
                    await target.edit(archived=True, locked=True, reason=f"VIP checkout encerrado: {reason}")
                except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                    pass
            return


async def _grant_or_reconcile_vip(guild: discord.Guild, row: dict) -> tuple[bool, str]:
    user_id = int(row.get("user_id") or 0)
    role_id = int(row.get("vip_role_id") or 0)
    current = await repositories.get_vip_member(guild.id, user_id)
    if current and bool(current.get("active")) and int(current.get("vip_role_id") or 0) == role_id:
        await repositories.extend_vip_member_expiration(guild.id, user_id, 30)
        await repositories.upsert_vip_member(guild.id, user_id, role_id, source="payment_renew")
        return True, "VIP renovado (+30 dias)."
    if current and bool(current.get("active")) and int(current.get("vip_role_id") or 0) != role_id:
        cfg = await get_guild_config(guild.id)
        result = await reconcile_vip_benefits(
            guild,
            user_id,
            old_role_id=int(current.get("vip_role_id") or 0),
            new_role_id=role_id,
            guild_config=cfg,
        )
        if not bool(result.get("ok", True)):
            errors = result.get("errors") or []
            return False, str(errors[0] if errors else "Falha na reconciliação.")
        expires_at = time.time() + (30 * 24 * 60 * 60)
        await repositories.upsert_vip_member(
            guild.id,
            user_id,
            role_id,
            source="payment_switch",
            expires_at=expires_at,
        )
        return True, "VIP trocado e reconciliado."
    expires_at = time.time() + (30 * 24 * 60 * 60)
    await repositories.upsert_vip_member(
        guild.id,
        user_id,
        role_id,
        source="payment_new",
        expires_at=expires_at,
        reset_expiration=True,
    )
    member = guild.get_member(user_id)
    role = guild.get_role(role_id)
    if member and role and role not in member.roles:
        try:
            await member.add_roles(role, reason="VIP aprovado via Pix")
        except (discord.Forbidden, discord.HTTPException):
            pass
    return True, "VIP aplicado."


async def apply_status_effects(guild: discord.Guild, row: dict, *, new_status: str, source: str) -> dict:
    current_status = str(row.get("status") or "").lower()
    status = str(new_status or "").lower()
    if not status:
        return {"ok": False, "error": "status inválido"}
    if current_status in PAYMENT_STATUS_FINAL and current_status == status:
        if status in {"cancelled", "expired"}:
            await close_payment_context(guild, row, reason=status)
        return {"ok": True, "idempotent": True, "status": status}
    updated = await repositories.update_vip_payment(int(row["id"]), {"status": status})
    if updated is None:
        return {"ok": False, "error": "Pagamento não encontrado."}

    user_id = int(updated.get("user_id") or 0)
    vip_role_id = int(updated.get("vip_role_id") or 0)
    amount = float(updated.get("amount_brl") or 0.0)
    mp_payment_id = str(updated.get("mp_payment_id") or "")
    if status == "approved":
        ok, detail = await _grant_or_reconcile_vip(guild, updated)
        if ok:
            await _log_vip_renewal_event(
                guild,
                user_id=user_id,
                vip_role_id=vip_role_id,
                detail=detail,
                source=source,
            )
        await log_vip_payment_event(
            guild,
            title="Pagamento VIP aprovado",
            user_id=user_id,
            vip_role_id=vip_role_id,
            amount_brl=amount,
            status=status,
            payment_id=mp_payment_id,
            detail=f"{source}: {detail}",
        )
        return {"ok": ok, "status": status, "detail": detail}
    if status in {"refunded", "charged_back"}:
        cfg = await get_guild_config(guild.id)
        await revoke_vip_benefits(guild, user_id, reason=f"payment_{status}", guild_config=cfg)
        await log_vip_payment_event(
            guild,
            title="Pagamento VIP estornado",
            user_id=user_id,
            vip_role_id=vip_role_id,
            amount_brl=amount,
            status=status,
            payment_id=mp_payment_id,
            detail=f"{source}: VIP revogado automaticamente.",
        )
        return {"ok": True, "status": status}
    if status in {"expired", "cancelled", "rejected"}:
        await close_payment_context(guild, updated, reason=status)
        await log_vip_payment_event(
            guild,
            title="Pagamento VIP encerrado",
            user_id=user_id,
            vip_role_id=vip_role_id,
            amount_brl=amount,
            status=status,
            payment_id=mp_payment_id,
            detail=f"{source}: cobrança encerrada.",
        )
        return {"ok": True, "status": status}
    await log_vip_payment_event(
        guild,
        title="Pagamento VIP atualizado",
        user_id=user_id,
        vip_role_id=vip_role_id,
        amount_brl=amount,
        status=status,
        payment_id=mp_payment_id,
        detail=f"{source}: status intermediário.",
    )
    return {"ok": True, "status": status}


async def refresh_payment_from_gateway(guild: discord.Guild, row: dict, *, source: str) -> dict:
    mp_payment_id = str(row.get("mp_payment_id") or "").strip()
    if not mp_payment_id:
        return {"ok": False, "error": "Pagamento sem mp_payment_id."}
    gateway = await repositories.resolve_vip_payment_gateway(guild.id)
    access_token = str(gateway.get("access_token") or "").strip()
    try:
        payment_data = await asyncio.to_thread(
            mercadopago.get_payment,
            mp_payment_id,
            access_token=access_token,
        )
    except mercadopago.MercadoPagoError as exc:
        return {"ok": False, "error": str(exc)}
    status = mercadopago.map_mp_status(payment_data.get("status"), payment_data.get("status_detail"))
    if not str(row.get("mp_external_reference") or "").strip() and payment_data.get("external_reference"):
        await repositories.update_vip_payment(int(row["id"]), {"mp_external_reference": str(payment_data.get("external_reference"))})
    return await apply_status_effects(guild, row, new_status=status, source=source)


async def expire_pending_payments_once(guild: discord.Guild, now_ts: float | None = None) -> int:
    now = float(now_ts if now_ts is not None else time.time())
    rows = await repositories.list_expired_pending_vip_payments(now)
    changed = 0
    for row in rows:
        if int(row.get("guild_id") or 0) != int(guild.id):
            continue
        result = await apply_status_effects(guild, row, new_status="expired", source="scheduler")
        if result.get("ok"):
            changed += 1
    return changed


def webhook_signature_valid(headers: dict, body: bytes, *, webhook_secret: str = "") -> bool:
    secret = str(webhook_secret or getattr(config, "MP_WEBHOOK_SECRET", "") or "").strip()
    if not secret:
        return bool(getattr(config, "MP_ALLOW_UNSIGNED_WEBHOOKS", False))
    header_direct = str(headers.get("x-webhook-secret") or "").strip()
    if header_direct and header_direct == secret:
        return True
    import hmac
    import hashlib

    expected = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    sig_raw = str(headers.get("x-signature") or headers.get("x-webhook-signature") or "").strip()
    if sig_raw.startswith("v1="):
        sig_raw = sig_raw.split("v1=", 1)[1].split(",", 1)[0].strip()
    return bool(sig_raw) and hmac.compare_digest(sig_raw, expected)
