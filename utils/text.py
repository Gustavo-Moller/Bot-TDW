def truncate_text(text: str | None, limit: int, default: str = "") -> str:
    value = text if text is not None else default
    if len(value) <= limit:
        return value
    return f"{value[: limit - 3]}..."
