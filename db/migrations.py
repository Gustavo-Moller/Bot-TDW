"""
Database migrations and table initialization.

Handles table creation and JSON data migration for the bot.
"""

import json
import os
from pathlib import Path

from db import database
from db import repositories
from db.schema_helpers import ensure_column, ensure_index
from db.schema_versioning import apply_schema_migrations

# Paths
BASE_DIR = Path(__file__).parent.parent
DATA_DIR = BASE_DIR / "data"
MUTES_FILE = DATA_DIR / "mutes.json"
COUNTERS_FILE = DATA_DIR / "counters.json"


def _load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _table_has_rows(table: str) -> bool:
    row = database.fetchone(f"SELECT 1 FROM {table} LIMIT 1")
    return row is not None


def _migrate_json_data():
    """Migrate legacy JSON data to SQLite database."""
    if os.path.exists(MUTES_FILE) and not _table_has_rows("mutes"):
        data = _load_json(MUTES_FILE, {})
        for guild_id, users in data.items():
            for user_id, info in users.items():
                database.execute(
                    """
                    INSERT OR REPLACE INTO mutes (guild_id, user_id, role, expires_at, reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(guild_id),
                        int(user_id),
                        info.get("role") or "castigo",
                        info.get("expires_at"),
                        info.get("reason") or "Sem motivo",
                    ),
                )

    if os.path.exists(COUNTERS_FILE) and not _table_has_rows("counters"):
        data = _load_json(COUNTERS_FILE, {})
        for guild_id, users in data.items():
            for user_id, info in users.items():
                database.execute(
                    """
                    INSERT OR REPLACE INTO counters (guild_id, user_id, total_joins, total_leaves, fakes)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        int(guild_id),
                        int(user_id),
                        int(info.get("total_joins", 0)),
                        int(info.get("total_leaves", 0)),
                        int(info.get("fakes", 0)),
                    ),
                )


def init_db():
    """Initialize all database tables."""
    os.makedirs(DATA_DIR, exist_ok=True)
    
    # Mutes table
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS mutes (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            role TEXT NOT NULL,
            expires_at REAL,
            reason TEXT,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    
    # Counters table
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS counters (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            total_joins INTEGER NOT NULL DEFAULT 0,
            total_leaves INTEGER NOT NULL DEFAULT 0,
            fakes INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    
    # Voice time tracking
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS voice_time (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            total_seconds INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS voice_sessions (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            started_at REAL NOT NULL,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    
    # XP system
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS xp_totals (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            tenant_owner_id INTEGER NOT NULL DEFAULT 0,
            total_xp INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    ensure_column("xp_totals", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    ensure_index("idx_xp_totals_tenant_guild_user", "xp_totals", "tenant_owner_id, guild_id, user_id")
    
    # Social/Instagram tables
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS insta_posts (
            message_id INTEGER PRIMARY KEY,
            channel_id INTEGER NOT NULL,
            author_id INTEGER NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS insta_likes (
            message_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (message_id, user_id)
        )
        """
    )
    
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS insta_comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at REAL NOT NULL
        )
        """
    )
    
    # VIP features
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_calls (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            channel_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id)
        )
        """
    )
    
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_custom_roles (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            role_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id)
        )
        """
    )
    
    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_shawty_assignments (
            guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL,
            target_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, owner_id, target_id)
        )
        """
    )

    database.execute(
        """
        CREATE TABLE IF NOT EXISTS vip_members (
            guild_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            tenant_owner_id INTEGER NOT NULL DEFAULT 0,
            vip_role_id INTEGER NOT NULL,
            source TEXT NOT NULL DEFAULT 'automatico',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            expires_at REAL,
            active INTEGER NOT NULL DEFAULT 1,
            PRIMARY KEY (guild_id, user_id)
        )
        """
    )
    ensure_column("vip_members", "tenant_owner_id INTEGER NOT NULL DEFAULT 0")
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_vip_members_guild_active ON vip_members (guild_id, active)"
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_vip_members_guild_user ON vip_members (guild_id, user_id)"
    )
    database.execute(
        "CREATE INDEX IF NOT EXISTS idx_vip_members_guild_active_expires ON vip_members (guild_id, active, expires_at)"
    )
    ensure_index(
        "idx_vip_members_tenant_guild_active",
        "vip_members",
        "tenant_owner_id, guild_id, active",
    )
    
    # Initialize guild config and custom embeds tables
    repositories.init_guild_config_table()
    repositories.init_custom_embeds_table()
    repositories.init_vip_payment_tables()
    repositories.init_blacklist_table()
    repositories.init_warns_table()
    repositories.init_suggestions_tables()
    repositories.init_giveaways_tables()
    repositories.init_recruitment_tables()
    repositories.init_tenancy_tables()
    repositories.init_member_growth_table()
    apply_schema_migrations()
    
    # Migrate legacy JSON data
    _migrate_json_data()
