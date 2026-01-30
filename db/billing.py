import time
from datetime import datetime, timezone

from db import database


def _utc_now():
    return datetime.now(timezone.utc).isoformat()


def _now_ts():
    return int(time.time())


def init_billing_table():
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS billing_subscriptions (
            user_key TEXT PRIMARY KEY,
            provider TEXT NOT NULL,
            user_id TEXT NOT NULL,
            email TEXT,
            customer_id TEXT,
            subscription_id TEXT,
            status TEXT,
            current_period_end INTEGER,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )


def get_subscription(user_key: str):
    row = database.fetchone(
        """
        SELECT user_key, provider, user_id, email, customer_id, subscription_id,
               status, current_period_end, created_at, updated_at
        FROM billing_subscriptions
        WHERE user_key = ?
        """,
        (user_key,),
    )
    if not row:
        return None
    return {
        "user_key": row[0],
        "provider": row[1],
        "user_id": row[2],
        "email": row[3],
        "customer_id": row[4],
        "subscription_id": row[5],
        "status": row[6],
        "current_period_end": row[7],
        "created_at": row[8],
        "updated_at": row[9],
    }


def upsert_subscription(
    *,
    user_key: str,
    provider: str,
    user_id: str,
    email: str | None,
    customer_id: str | None,
    subscription_id: str | None,
    status: str | None,
    current_period_end: int | None,
):
    existing = get_subscription(user_key)
    created_at = existing["created_at"] if existing else _utc_now()
    database.execute(
        """
        INSERT INTO billing_subscriptions (
            user_key, provider, user_id, email, customer_id, subscription_id,
            status, current_period_end, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(user_key) DO UPDATE SET
            email = excluded.email,
            customer_id = excluded.customer_id,
            subscription_id = excluded.subscription_id,
            status = excluded.status,
            current_period_end = excluded.current_period_end,
            updated_at = excluded.updated_at
        """,
        (
            user_key,
            provider,
            user_id,
            email,
            customer_id,
            subscription_id,
            status,
            current_period_end,
            created_at,
            _utc_now(),
        ),
    )


def update_subscription_by_id(subscription_id: str, status: str, current_period_end: int | None):
    database.execute(
        """
        UPDATE billing_subscriptions
        SET status = ?, current_period_end = ?, updated_at = ?
        WHERE subscription_id = ?
        """,
        (status, current_period_end, _utc_now(), subscription_id),
    )


def update_customer_for_user(user_key: str, customer_id: str):
    database.execute(
        """
        UPDATE billing_subscriptions
        SET customer_id = ?, updated_at = ?
        WHERE user_key = ?
        """,
        (customer_id, _utc_now(), user_key),
    )


def get_user_by_subscription(subscription_id: str):
    row = database.fetchone(
        """
        SELECT user_key
        FROM billing_subscriptions
        WHERE subscription_id = ?
        """,
        (subscription_id,),
    )
    return row[0] if row else None


def has_active_subscription(user_key: str) -> bool:
    data = get_subscription(user_key)
    if not data:
        return False
    status = (data.get("status") or "").lower()
    if status not in {"active", "trialing"}:
        return False
    end_ts = data.get("current_period_end") or 0
    return end_ts > _now_ts()
