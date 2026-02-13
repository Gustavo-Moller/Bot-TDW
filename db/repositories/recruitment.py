"""
Recruitment and Migration Repository

Manages migration requests, recruit tracking, and invite tracking.
"""

import time
from typing import List, Optional, Dict, Tuple
from db import database


def init_recruitment_tables() -> None:
    """Initialize tables for migrations, recruits, and invite tracking."""
    # Migrations table
    database.execute("""
        CREATE TABLE IF NOT EXISTS migrations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            leader_id INTEGER NOT NULL,
            family_name TEXT NOT NULL,
            member_count INTEGER NOT NULL,
            from_server TEXT,
            status TEXT NOT NULL DEFAULT 'pending', -- pending, approved, rejected
            channel_id INTEGER DEFAULT 0, -- Channel created/assigned for them (optional)
            created_at REAL NOT NULL,
            approved_at REAL DEFAULT 0,
            approved_by INTEGER DEFAULT 0
        )
    """)
    database.execute("CREATE INDEX IF NOT EXISTS idx_migrations_guild_status ON migrations (guild_id, status)")

    # Recruits table (who recruited who)
    database.execute("""
        CREATE TABLE IF NOT EXISTS recruits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            guild_id INTEGER NOT NULL,
            recruiter_id INTEGER NOT NULL,
            recruit_id INTEGER NOT NULL,
            method TEXT NOT NULL, -- 'invite_code', 'manual_command'
            created_at REAL NOT NULL,
            UNIQUE(guild_id, recruit_id)
        )
    """)
    database.execute("CREATE INDEX IF NOT EXISTS idx_recruits_recruiter ON recruits (guild_id, recruiter_id)")

    # Invite tracker table (persistent cache)
    database.execute("""
        CREATE TABLE IF NOT EXISTS invite_tracker (
            guild_id INTEGER NOT NULL,
            code TEXT NOT NULL,
            uses INTEGER NOT NULL DEFAULT 0,
            inviter_id INTEGER NOT NULL,
            created_at REAL NOT NULL,
            PRIMARY KEY (guild_id, code)
        )
    """)


# --- Migrations ---

def create_migration(
    guild_id: int,
    leader_id: int,
    family_name: str,
    member_count: int,
    from_server: Optional[str] = None
) -> int:
    """Create a new migration request."""
    params = (guild_id, leader_id, family_name, member_count, from_server, time.time())
    if database.current_backend() == "postgres":
        row = database.fetchone(
            """
            INSERT INTO migrations (
                guild_id, leader_id, family_name, member_count, from_server, created_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending')
            RETURNING id
            """,
            params,
        )
    else:
        database.execute(
            """
            INSERT INTO migrations (
                guild_id, leader_id, family_name, member_count, from_server, created_at, status
            ) VALUES (?, ?, ?, ?, ?, ?, 'pending')
            """,
            params,
        )
        row = database.fetchone("SELECT last_insert_rowid()")
    return row[0] if row else 0


def get_migration(migration_id: int) -> Optional[dict]:
    """Get migration by ID."""
    row = database.fetchone(
        "SELECT * FROM migrations WHERE id = ?",
        (migration_id,)
    )
    if not row:
        return None
    return _migration_row_to_dict(row)


def update_migration_status(
    migration_id: int,
    status: str,
    approved_by: Optional[int] = None
) -> None:
    """Update migration status (approved/rejected)."""
    approved_at = time.time() if status == 'approved' else 0
    approved_by_val = approved_by if approved_by else 0
    
    database.execute(
        """
        UPDATE migrations 
        SET status = ?, approved_at = ?, approved_by = ?
        WHERE id = ?
        """,
        (status, approved_at, approved_by_val, migration_id)
    )


def get_pending_migrations(guild_id: int) -> List[dict]:
    """Get all pending migrations for a guild."""
    rows = database.fetchall(
        "SELECT * FROM migrations WHERE guild_id = ? AND status = 'pending' ORDER BY created_at ASC",
        (guild_id,)
    )
    return [_migration_row_to_dict(row) for row in rows]


def _migration_row_to_dict(row: tuple) -> dict:
    return {
        "id": row[0],
        "guild_id": row[1],
        "leader_id": row[2],
        "family_name": row[3],
        "member_count": row[4],
        "from_server": row[5],
        "status": row[6],
        "channel_id": row[7],
        "created_at": row[8],
        "approved_at": row[9],
        "approved_by": row[10],
    }


# --- Recruits ---

def add_recruit(
    guild_id: int,
    recruiter_id: int,
    recruit_id: int,
    method: str
) -> bool:
    """
    Add a recruitment record.
    Returns True if successful, False if recruit already has a recruiter.
    """
    try:
        database.execute(
            """
            INSERT INTO recruits (guild_id, recruiter_id, recruit_id, method, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (guild_id, recruiter_id, recruit_id, method, time.time())
        )
        return True
    except Exception:
        # Likely UNIQUE constraint failed (recruit already recorded)
        return False


def get_recruiter(guild_id: int, recruit_id: int) -> Optional[int]:
    """Get the recruiter ID for a user."""
    row = database.fetchone(
        "SELECT recruiter_id FROM recruits WHERE guild_id = ? AND recruit_id = ?",
        (guild_id, recruit_id)
    )
    return row[0] if row else None


def count_recruits(guild_id: int, recruiter_id: int) -> int:
    """Count how many users a person has recruited."""
    row = database.fetchone(
        "SELECT COUNT(*) FROM recruits WHERE guild_id = ? AND recruiter_id = ?",
        (guild_id, recruiter_id)
    )
    return row[0] if row else 0


def get_top_recruiters(guild_id: int, limit: int = 10) -> List[Tuple[int, int]]:
    """Get top recruiters. Returns list of (recruiter_id, count)."""
    rows = database.fetchall(
        """
        SELECT recruiter_id, COUNT(*) as count
        FROM recruits
        WHERE guild_id = ?
        GROUP BY recruiter_id
        ORDER BY count DESC
        LIMIT ?
        """,
        (guild_id, limit)
    )
    return [(row[0], row[1]) for row in rows]


# --- Invite Tracker ---

def update_invite_tracker(guild_id: int, code: str, uses: int, inviter_id: int) -> None:
    """Update or insert an invite record."""
    database.execute(
        """
        INSERT INTO invite_tracker (guild_id, code, uses, inviter_id, created_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(guild_id, code) DO UPDATE SET
            uses = excluded.uses,
            inviter_id = excluded.inviter_id
        """,
        (guild_id, code, uses, inviter_id, time.time())
    )


def get_cached_invites(guild_id: int) -> Dict[str, dict]:
    """
    Get all tracked invites for a guild.
    Returns dict: {code: {'uses': int, 'inviter_id': int}}
    """
    rows = database.fetchall(
        "SELECT code, uses, inviter_id FROM invite_tracker WHERE guild_id = ?",
        (guild_id,)
    )
    return {row[0]: {'uses': row[1], 'inviter_id': row[2]} for row in rows}


def remove_invite_tracker(guild_id: int, code: str) -> None:
    """Remove an invite from tracker."""
    database.execute(
        "DELETE FROM invite_tracker WHERE guild_id = ? AND code = ?",
        (guild_id, code)
    )
