"""Input validation for systems and categories. Pure functions, no I/O."""
import ipaddress
import re
from urllib.parse import urlparse

from database.errors import ValidationError
from database.schemas import CHECK_TYPES

_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9_-]{0,61}[A-Za-z0-9])?)"
    r"(\.[A-Za-z0-9]([A-Za-z0-9_-]{0,61}[A-Za-z0-9])?)*$")
_IPV4_LIKE = re.compile(r"^\d+\.\d+\.\d+\.\d+$")


def _valid_host(host: str) -> bool:
    if not host:
        return False
    if _IPV4_LIKE.match(host):
        try:
            ipaddress.IPv4Address(host)
            return True
        except ValueError:
            return False
    try:
        ipaddress.IPv6Address(host.strip("[]"))
        return True
    except ValueError:
        pass
    return bool(_HOSTNAME.match(host))


def _to_int(value):
    if isinstance(value, bool):
        raise ValueError
    if isinstance(value, float) and not value.is_integer():
        raise ValueError
    return int(str(value).strip()) if not isinstance(value, int) else value


def _blank(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def validate_address(address, check_type) -> str | None:
    """Return an error message, or None when valid."""
    if _blank(address):
        return "Address is required."
    address = str(address).strip()
    if "://" in address:
        if check_type not in ("HTTP", "HTTPS"):
            return "URLs are only allowed for HTTP/HTTPS checks."
        u = urlparse(address)
        if u.scheme not in ("http", "https") or not _valid_host(u.hostname or ""):
            return "Invalid URL."
        try:
            u.port
        except ValueError:
            return "Invalid port in URL."
        return None
    if "/" in address or " " in address:
        return "Invalid address."
    host = address
    if address.count(":") == 1:
        host, port = address.split(":")
        try:
            if not 1 <= int(port) <= 65535:
                return "Invalid port in address."
        except ValueError:
            return "Invalid port in address."
    return None if _valid_host(host) else "Invalid IP address or host name."


def validate_system(data: dict) -> dict:
    """Validate and normalise a system record. Raises ValidationError."""
    errors: dict[str, str] = {}
    out: dict = {}

    name = (data.get("system_name") or "").strip()
    if not name:
        errors["system_name"] = "System name is required."
    out["system_name"] = name
    out["description"] = (data.get("description") or "").strip()
    out["category_id"] = (data.get("category_id") or "").strip()
    if not out["category_id"]:
        errors["category_id"] = "Category is required."

    ctype = str(data.get("check_type") or "").strip().upper()
    if ctype not in CHECK_TYPES:
        errors["check_type"] = f"Check type must be one of {', '.join(CHECK_TYPES)}."
    out["check_type"] = ctype

    addr_err = validate_address(data.get("address"), ctype)
    if addr_err:
        errors["address"] = addr_err
    out["address"] = str(data.get("address") or "").strip()

    port = data.get("port")
    if _blank(port):
        out["port"] = None
        if ctype == "TCP":
            errors["port"] = "Port is required for TCP checks."
    else:
        try:
            p = _to_int(port)
            if not 1 <= p <= 65535:
                raise ValueError
            out["port"] = p
        except (ValueError, TypeError):
            errors["port"] = "Port must be a whole number from 1 to 65535."

    path = (data.get("health_path") or "").strip()
    if path and not path.startswith("/"):
        errors["health_path"] = "Health path must start with '/'."
    out["health_path"] = path

    def num(field, lo, hi, default, label):
        v = data.get(field)
        if _blank(v):
            out[field] = default
            return
        try:
            n = _to_int(v)
            if not lo <= n <= hi:
                raise ValueError
            out[field] = n
        except (ValueError, TypeError):
            errors[field] = f"{label} must be a whole number from {lo} to {hi}."

    num("expected_status", 100, 599, 200, "Expected status")
    num("timeout_seconds", 1, 300, 5, "Timeout")
    num("check_interval", 5, 86400, 30, "Check interval")

    enabled = data.get("is_enabled", True)
    out["is_enabled"] = (enabled.strip().lower() in ("true", "1", "yes")
                         if isinstance(enabled, str) else bool(enabled))

    if errors:
        raise ValidationError(errors)
    return out


def validate_category(data: dict) -> dict:
    name = (data.get("category_name") or "").strip()
    if not name:
        raise ValidationError({"category_name": "Category name is required."})
    if len(name) > 100:
        raise ValidationError({"category_name": "Category name is too long."})
    return {"category_name": name,
            "description": (data.get("description") or "").strip()}
