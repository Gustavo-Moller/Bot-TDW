def parse_duration_to_seconds(value: str | None) -> int | None:
    if not value:
        return None
    value = value.strip().lower()
    if not value:
        return None
    unit = value[-1]
    number_part = value[:-1] if unit.isalpha() else value
    if unit.isalpha() and unit not in {"s", "m", "h", "d"}:
        return None
    try:
        amount = int(number_part)
    except ValueError:
        return None
    if amount <= 0:
        return None
    multiplier = {"s": 1, "m": 60, "h": 3600, "d": 86400}
    return amount * multiplier.get(unit, 1)
