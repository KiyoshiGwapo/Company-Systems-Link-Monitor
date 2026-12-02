from datetime import datetime

DASH = "—"


def format_ms(ms) -> str:
    return DASH if ms is None else f"{ms} ms"


def format_ts(iso: str) -> str:
    """HH:MM:SS for today, full date-time otherwise; DASH when empty."""
    if not iso:
        return DASH
    try:
        dt = datetime.fromisoformat(iso)
    except ValueError:
        return str(iso)
    return dt.strftime("%H:%M:%S") if dt.date() == datetime.now().date() \
        else dt.strftime("%Y-%m-%d %H:%M:%S")
