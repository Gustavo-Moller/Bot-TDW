import asyncio
import json
import time
import uuid
import threading
from decimal import Decimal, InvalidOperation

from db import database
from db.schema_helpers import ensure_column, ensure_index


DEFAULT_SETTINGS = {
    "mp_enabled": False,
    "vip_purchase_channel_id": 0,
    "vip_purchase_log_channel_id": 0,
    "vip_price_map": {},
    "vip_pix_expire_minutes": 15,
}

PAYMENT_SELECT_COLUMNS = (
    "id, guild_id, user_id, vip_role_id, amount_brl, currency, "
    "payer_name, payer_email, payer_document, payer_phone, coupon, "
    "mp_payment_id, mp_external_reference, qr_code_text, qr_code_base64, status, "
    "source_message_id, source_channel_id, source_thread_id, "
    "created_at, updated_at, expires_at, tenant_owner_id"
)

_vip_payment_tables_ready = False
_vip_payment_tables_lock = threading.Lock()


def _to_bool(value) -> bool:
    return bool(int(value or 0))


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


def _normalize_price_map(raw) -> dict[str, str]:
    if not isinstance(raw, dict):
        return {}
    clean: dict[str, str] = {}
    for role_id, amount in raw.items():
        role_txt = str(role_id or "").strip()
        if not role_txt.isdigit():
            continue
        amount_txt = str(amount or "").strip().replace(",", ".")
        try:
            dec = Decimal(amount_txt)
        except (InvalidOperation, ValueError):
            continue
        if dec < Decimal("0.01"):
            continue
        clean[role_txt] = format(dec.quantize(Decimal("0.01")), "f")
    return clean


def init_vip_payment_tables() -> None:
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_payment_settings (
            guild_id INTEGER PRIMARY KEY,
            mp_enabled INTEGER NOT NULL DEFAULT 0,
            vip_purchase_channel_id INTEGER NOT NULL DEFAULT 0,
            vip_purchase_log_channel_id INTEGER NOT NULL DEFAULT 0,
            vip_price_map TEXT NOT NULL DEFAULT '{}',
            vip_pix_expire_minutes INTEGER NOT NULL DEFAULT 15,
            updated_at REAL NOT NULL DEFAULT 0
        )
        """
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            vip_role_id INTEGER NOT NULL,
            amount_brl REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'BRL',
            payer_name TEXT NOT NULL,
            payer_email TEXT NOT NULL,
            payer_document TEXT NOT NULL,
            payer_phone TEXT NOT NULL,
            coupon TEXT,
            mp_payment_id TEXT,
            mp_external_reference TEXT NOT NULL UNIQUE,
            qr_code_text TEXT,
            qr_code_base64 TEXT,
            status TEXT NOT NULL DEFAULT 'created',
            source_message_id INTEGER NOT NULL DEFAULT 0,
            source_channel_id INTEGER NOT NULL DEFAULT 0,
            source_thread_id INTEGER NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            expires_at REAL,
            tenant_owner_id INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    ensure_column("vip_payments", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_index(
        "idx_vip_payments_guild_user_status",
        "vip_payments",
        "guild_id, user_id, status",
    )
    ensure_index(
        "idx_vip_payments_mp_external_ref",
        "vip_payments",
        "mp_external_reference",
    )
    ensure_index(
        "idx_vip_payments_mp_payment_id",
        "vip_payments",
        "mp_payment_id",
    )
    ensure_index(
        "idx_vip_payments_status_expires",
        "vip_payments",
        "status, expires_at",
    )
    ensure_index(
        "idx_vip_payments_tenant_guild_status",
        "vip_payments",
        "tenant_owner_id, guild_id, status",
    )
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_webhook_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            payment_id TEXT NOT NULL,
            external_reference TEXT NOT NULL DEFAULT '',
            event_type TEXT NOT NULL DEFAULT '',
            payload_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            next_retry_at REAL NOT NULL
        )
        """
    )
    ensure_index(
        "idx_vip_webhook_events_status_retry",
        "vip_webhook_events",
        "status, next_retry_at",
    )
    ensure_index(
        "idx_vip_webhook_events_payment",
        "vip_webhook_events",
        "payment_id",
    )


def _ensure_vip_payment_tables() -> None:
    global _vip_payment_tables_ready
    if _vip_payment_tables_ready:
        return
    with _vip_payment_tables_lock:
        if _vip_payment_tables_ready:
            return
        init_vip_payment_tables()
        _vip_payment_tables_ready = True


def _serialize_payment_row(row):
    if not row:
        return None
    return {
        "id": int(row[0]),
        "guild_id": int(row[1]),
        "user_id": int(row[2]),
        "vip_role_id": int(row[3]),
        "amount_brl": float(row[4] or 0.0),
        "currency": str(row[5] or "BRL"),
        "payer_name": str(row[6] or ""),
        "payer_email": str(row[7] or ""),
        "payer_document": str(row[8] or ""),
        "payer_phone": str(row[9] or ""),
        "coupon": str(row[10] or ""),
        "mp_payment_id": str(row[11] or ""),
        "mp_external_reference": str(row[12] or ""),
        "qr_code_text": str(row[13] or ""),
        "qr_code_base64": str(row[14] or ""),
        "status": str(row[15] or "created"),
        "source_message_id": int(row[16] or 0),
        "source_channel_id": int(row[17] or 0),
        "source_thread_id": int(row[18] or 0),
        "created_at": float(row[19] or 0.0),
        "updated_at": float(row[20] or 0.0),
        "expires_at": float(row[21]) if row[21] is not None else None,
        "tenant_owner_id": int(row[22] or 0),
    }


def _get_vip_payment_settings(guild_id: int) -> dict:
    row = database.fetchone(
        """
        SELECT mp_enabled, vip_purchase_channel_id, vip_purchase_log_channel_id, vip_price_map, vip_pix_expire_minutes
        FROM vip_payment_settings
        WHERE guild_id = ?
        """,
        (int(guild_id),),
    )
    if not row:
        return dict(DEFAULT_SETTINGS)
    try:
        raw_map = json.loads(str(row[3] or "{}"))
    except json.JSONDecodeError:
        raw_map = {}
    return {
        "mp_enabled": _to_bool(row[0]),
        "vip_purchase_channel_id": _to_int(row[1]),
        "vip_purchase_log_channel_id": _to_int(row[2]),
        "vip_price_map": _normalize_price_map(raw_map),
        "vip_pix_expire_minutes": max(5, min(120, _to_int(row[4], 15))),
    }


async def get_vip_payment_settings(guild_id: int) -> dict:
    return await asyncio.to_thread(_get_vip_payment_settings, guild_id)


def _upsert_vip_payment_settings(guild_id: int, updates: dict) -> dict:
    current = _get_vip_payment_settings(guild_id)
    payload = {
        "mp_enabled": bool(updates.get("mp_enabled", current["mp_enabled"])),
        "vip_purchase_channel_id": max(0, _to_int(updates.get("vip_purchase_channel_id", current["vip_purchase_channel_id"]))),
        "vip_purchase_log_channel_id": max(0, _to_int(updates.get("vip_purchase_log_channel_id", current["vip_purchase_log_channel_id"]))),
        "vip_price_map": _normalize_price_map(updates.get("vip_price_map", current["vip_price_map"])),
        "vip_pix_expire_minutes": max(5, min(120, _to_int(updates.get("vip_pix_expire_minutes", current["vip_pix_expire_minutes"]), 15))),
    }
    database.execute(
        """
        INSERT INTO vip_payment_settings (
            guild_id, mp_enabled, vip_purchase_channel_id, vip_purchase_log_channel_id, vip_price_map, vip_pix_expire_minutes, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(guild_id) DO UPDATE SET
            mp_enabled = excluded.mp_enabled,
            vip_purchase_channel_id = excluded.vip_purchase_channel_id,
            vip_purchase_log_channel_id = excluded.vip_purchase_log_channel_id,
            vip_price_map = excluded.vip_price_map,
            vip_pix_expire_minutes = excluded.vip_pix_expire_minutes,
            updated_at = excluded.updated_at
        """,
        (
            int(guild_id),
            1 if payload["mp_enabled"] else 0,
            int(payload["vip_purchase_channel_id"]),
            int(payload["vip_purchase_log_channel_id"]),
            json.dumps(payload["vip_price_map"], ensure_ascii=True),
            int(payload["vip_pix_expire_minutes"]),
            float(time.time()),
        ),
    )
    return payload


async def upsert_vip_payment_settings(guild_id: int, updates: dict) -> dict:
    return await asyncio.to_thread(_upsert_vip_payment_settings, guild_id, updates)


def _create_vip_payment(
    *,
    guild_id: int,
    user_id: int,
    vip_role_id: int,
    amount_brl: float,
    payer_name: str,
    payer_email: str,
    payer_document: str,
    payer_phone: str,
    coupon: str = "",
    mp_payment_id: str = "",
    mp_external_reference: str = "",
    qr_code_text: str = "",
    qr_code_base64: str = "",
    status: str = "created",
    source_message_id: int = 0,
    source_channel_id: int = 0,
    source_thread_id: int = 0,
    expires_at: float | None = None,
    tenant_owner_id: int = 0,
):
    now = time.time()
    ext_ref = str(mp_external_reference or "").strip() or f"vip-{int(guild_id)}-{int(user_id)}-{uuid.uuid4().hex[:12]}"
    database.execute(
        """
        INSERT INTO vip_payments (
            guild_id, user_id, vip_role_id, amount_brl, currency,
            payer_name, payer_email, payer_document, payer_phone, coupon,
            mp_payment_id, mp_external_reference, qr_code_text, qr_code_base64, status,
            source_message_id, source_channel_id, source_thread_id,
            created_at, updated_at, expires_at, tenant_owner_id
        )
        VALUES (?, ?, ?, ?, 'BRL', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            int(guild_id),
            int(user_id),
            int(vip_role_id),
            float(amount_brl),
            str(payer_name or "").strip(),
            str(payer_email or "").strip(),
            str(payer_document or "").strip(),
            str(payer_phone or "").strip(),
            str(coupon or "").strip(),
            str(mp_payment_id or "").strip(),
            ext_ref,
            str(qr_code_text or "").strip(),
            str(qr_code_base64 or "").strip(),
            str(status or "created").strip().lower(),
            int(source_message_id or 0),
            int(source_channel_id or 0),
            int(source_thread_id or 0),
            float(now),
            float(now),
            float(expires_at) if expires_at is not None else None,
            int(tenant_owner_id or 0),
        ),
    )
    row = database.fetchone(
        f"SELECT {PAYMENT_SELECT_COLUMNS} FROM vip_payments WHERE mp_external_reference = ?",
        (ext_ref,),
    )
    return _serialize_payment_row(row)


async def create_vip_payment(**kwargs):
    return await asyncio.to_thread(_create_vip_payment, **kwargs)


def _get_vip_payment_by_id(local_id: int):
    row = database.fetchone(
        f"SELECT {PAYMENT_SELECT_COLUMNS} FROM vip_payments WHERE id = ?",
        (int(local_id),),
    )
    return _serialize_payment_row(row)


async def get_vip_payment_by_id(local_id: int):
    return await asyncio.to_thread(_get_vip_payment_by_id, local_id)


def _get_vip_payment_by_mp_payment_id(mp_payment_id: str):
    row = database.fetchone(
        f"SELECT {PAYMENT_SELECT_COLUMNS} FROM vip_payments WHERE mp_payment_id = ?",
        (str(mp_payment_id or "").strip(),),
    )
    return _serialize_payment_row(row)


async def get_vip_payment_by_mp_payment_id(mp_payment_id: str):
    return await asyncio.to_thread(_get_vip_payment_by_mp_payment_id, mp_payment_id)


def _get_vip_payment_by_external_reference(external_reference: str):
    row = database.fetchone(
        f"SELECT {PAYMENT_SELECT_COLUMNS} FROM vip_payments WHERE mp_external_reference = ?",
        (str(external_reference or "").strip(),),
    )
    return _serialize_payment_row(row)


async def get_vip_payment_by_external_reference(external_reference: str):
    return await asyncio.to_thread(_get_vip_payment_by_external_reference, external_reference)


def _update_vip_payment(local_id: int, updates: dict):
    allowed = {
        "status",
        "mp_payment_id",
        "mp_external_reference",
        "qr_code_text",
        "qr_code_base64",
        "source_message_id",
        "source_channel_id",
        "source_thread_id",
        "expires_at",
    }
    sets: list[str] = []
    params: list = []
    for key, value in (updates or {}).items():
        if key not in allowed:
            continue
        sets.append(f"{key} = ?")
        if key in {"source_message_id", "source_channel_id", "source_thread_id"}:
            params.append(int(value or 0))
        elif key == "expires_at":
            params.append(float(value) if value is not None else None)
        else:
            params.append(str(value or "").strip() if key != "status" else str(value or "").strip().lower())
    if not sets:
        return _get_vip_payment_by_id(local_id)
    sets.append("updated_at = ?")
    params.append(float(time.time()))
    params.append(int(local_id))
    database.execute(f"UPDATE vip_payments SET {', '.join(sets)} WHERE id = ?", tuple(params))
    return _get_vip_payment_by_id(local_id)


async def update_vip_payment(local_id: int, updates: dict):
    return await asyncio.to_thread(_update_vip_payment, local_id, updates)


def _list_expired_pending_vip_payments(now_ts: float):
    rows = database.fetchall(
        """
        SELECT """
        + PAYMENT_SELECT_COLUMNS
        + """
        FROM vip_payments
        WHERE status IN ('created', 'pending')
          AND expires_at IS NOT NULL
          AND expires_at <= ?
        ORDER BY expires_at ASC
        """,
        (float(now_ts),),
    )
    return [_serialize_payment_row(row) for row in rows]


async def list_expired_pending_vip_payments(now_ts: float):
    return await asyncio.to_thread(_list_expired_pending_vip_payments, now_ts)


def _create_vip_webhook_event(
    *,
    payment_id: str,
    external_reference: str = "",
    event_type: str = "",
    payload: dict | None = None,
    next_retry_at: float | None = None,
) -> int:
    _ensure_vip_payment_tables()
    now = float(time.time())
    retry_at = float(next_retry_at if next_retry_at is not None else now)
    params = (
        str(payment_id or "").strip(),
        str(external_reference or "").strip(),
        str(event_type or "").strip().lower(),
        json.dumps(payload or {}, ensure_ascii=True),
        now,
        now,
        retry_at,
    )
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO vip_webhook_events (
                payment_id, external_reference, event_type, payload_json, status,
                attempts, last_error, created_at, updated_at, next_retry_at
            )
            VALUES (?, ?, ?, ?, 'pending', 0, '', ?, ?, ?)
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO vip_webhook_events (
                payment_id, external_reference, event_type, payload_json, status,
                attempts, last_error, created_at, updated_at, next_retry_at
            )
            VALUES (?, ?, ?, ?, 'pending', 0, '', ?, ?, ?)
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    return int((row or [0])[0] or 0)


async def create_vip_webhook_event(**kwargs) -> int:
    return await asyncio.to_thread(_create_vip_webhook_event, **kwargs)


def _list_pending_vip_webhook_events(now_ts: float, limit: int = 50) -> list[dict]:
    _ensure_vip_payment_tables()
    rows = database.fetchall(
        """
        SELECT id, payment_id, external_reference, event_type, payload_json, status, attempts, last_error, created_at, updated_at, next_retry_at
        FROM vip_webhook_events
        WHERE status IN ('pending', 'retry')
          AND next_retry_at <= ?
        ORDER BY next_retry_at ASC, id ASC
        LIMIT ?
        """,
        (float(now_ts), max(1, int(limit or 50))),
    )
    items: list[dict] = []
    for row in rows:
        raw_payload = str(row[4] or "{}")
        try:
            payload = json.loads(raw_payload)
        except json.JSONDecodeError:
            payload = {}
        items.append(
            {
                "id": int(row[0] or 0),
                "payment_id": str(row[1] or ""),
                "external_reference": str(row[2] or ""),
                "event_type": str(row[3] or ""),
                "payload": payload,
                "status": str(row[5] or "pending"),
                "attempts": int(row[6] or 0),
                "last_error": str(row[7] or ""),
                "created_at": float(row[8] or 0.0),
                "updated_at": float(row[9] or 0.0),
                "next_retry_at": float(row[10] or 0.0),
            }
        )
    return items


async def list_pending_vip_webhook_events(now_ts: float, limit: int = 50) -> list[dict]:
    return await asyncio.to_thread(_list_pending_vip_webhook_events, now_ts, limit)


def _mark_vip_webhook_event_processed(event_id: int) -> None:
    _ensure_vip_payment_tables()
    now = float(time.time())
    database.execute(
        """
        UPDATE vip_webhook_events
        SET status = 'processed', updated_at = ?, next_retry_at = ?
        WHERE id = ?
        """,
        (now, now, int(event_id)),
    )


async def mark_vip_webhook_event_processed(event_id: int) -> None:
    await asyncio.to_thread(_mark_vip_webhook_event_processed, event_id)


def _mark_vip_webhook_event_retry(event_id: int, *, error: str, retry_at: float) -> None:
    _ensure_vip_payment_tables()
    now = float(time.time())
    database.execute(
        """
        UPDATE vip_webhook_events
        SET status = 'retry',
            attempts = attempts + 1,
            last_error = ?,
            updated_at = ?,
            next_retry_at = ?
        WHERE id = ?
        """,
        (str(error or "")[:500], now, float(retry_at), int(event_id)),
    )


async def mark_vip_webhook_event_retry(event_id: int, *, error: str, retry_at: float) -> None:
    await asyncio.to_thread(_mark_vip_webhook_event_retry, event_id, error=error, retry_at=retry_at)
