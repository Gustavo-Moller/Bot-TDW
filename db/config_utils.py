import json

from db.models import DEFAULT_ENABLED_MODULES

_ALLOWED_MODULES = set(DEFAULT_ENABLED_MODULES)


def _sql_literal(value) -> str:
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple, dict)):
        value = json.dumps(value)
    return "'" + str(value).replace("'", "''") + "'"


def _coerce_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _coerce_bool(value, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    return default


def _normalize_hhmm(value: str, default: str) -> str:
    raw = str(value or "").strip()
    parts = raw.split(":")
    if len(parts) != 2:
        return default
    if not parts[0].isdigit() or not parts[1].isdigit():
        return default
    hour = int(parts[0])
    minute = int(parts[1])
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        return default
    return f"{hour:02d}:{minute:02d}"


def _clamp_int(value, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, _coerce_int(value, minimum)))


def _normalize_ids(values) -> list[int]:
    ids = []
    for value in values or []:
        raw = str(value).strip()
        if not raw:
            continue
        if raw.isdigit():
            ids.append(int(raw))
    return sorted(set(ids))


def _normalize_modules(values, default_to_all: bool) -> list[str]:
    modules = []
    for value in values or []:
        name = str(value).strip().lower()
        if name in _ALLOWED_MODULES and name not in modules:
            modules.append(name)
    if not modules and default_to_all:
        return list(DEFAULT_ENABLED_MODULES)
    return modules


def _deserialize_json_list(value, default):
    if value is None:
        return list(default)
    if isinstance(value, (list, tuple, set)):
        return list(value)
    try:
        loaded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return list(default)
    if isinstance(loaded, list):
        return loaded
    return list(default)


def _deserialize_json_dict(value, default):
    if value is None:
        return dict(default)
    if isinstance(value, dict):
        return dict(value)
    try:
        loaded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return dict(default)
    if isinstance(loaded, dict):
        return loaded
    return dict(default)


def _normalize_digit_emoji_ids(values) -> dict[str, str]:
    mapping = {}
    if isinstance(values, dict):
        items = values.items()
    elif isinstance(values, (list, tuple)):
        items = values
    else:
        return mapping
    for key, value in items:
        digit = str(key).strip()
        emoji_id = str(value).strip()
        if digit in "0123456789" and emoji_id.isdigit():
            mapping[digit] = emoji_id
    return mapping


def _normalize_command_role_ids(values) -> dict[str, list[int]]:
    normalized = {}
    if not isinstance(values, dict):
        return normalized
    for name, roles in values.items():
        key = str(name).strip()
        if not key:
            continue
        normalized[key] = _normalize_ids(roles)
    return normalized


def _normalize_command_names(values) -> list[str]:
    names = []
    seen = set()
    for value in values or []:
        name = str(value).strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def _normalize_role_delete_action(value, default: str = "remove_roles") -> str:
    allowed = {"none", "remove_roles", "kick", "ban", "timeout"}
    action = str(value or "").strip().lower()
    if action in allowed:
        return action
    return default


def _normalize_label_list(values) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        raw_items = [line.strip() for line in values.replace("\r", "").split("\n")]
    elif isinstance(values, (list, tuple, set)):
        raw_items = [str(item).strip() for item in values]
    else:
        raw_items = [str(values).strip()]
    normalized = []
    seen = set()
    for item in raw_items:
        if not item:
            continue
        if item in seen:
            continue
        seen.add(item)
        normalized.append(item)
    return normalized
