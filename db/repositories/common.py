from typing import Any
from db.config_utils import _sql_literal

def _normalize_columns(columns: list[tuple[str, str, Any]]) -> list[tuple[str, str]]:
    """Convert column definitions to SQL-compatible format.
    
    Args:
        columns: List of (name, sql_type, default_value) tuples.
        
    Returns:
        List of (name, sql_definition) tuples with defaults included if present.
    """
    normalized = []
    for name, sql_type, default in columns:
        if default is None:
            definition = f"{name} {sql_type}"
        else:
            definition = f"{name} {sql_type} DEFAULT {_sql_literal(default)}"
        normalized.append((name, definition))
    return normalized


def _normalize_guild_id(value: int | str) -> int:
    """Convert value to normalized guild ID (int).
    
    Args:
        value: Guild ID as int or string.
        
    Returns:
        Guild ID as int.
    """
    return int(value)
