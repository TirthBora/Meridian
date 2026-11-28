"""Strict browser Origin handling (used for HTTP and WebSocket requests).

An origin is accepted only if it parses as ``http(s)://host[:port]`` with no
userinfo, path, query or fragment, and its normalized form is in an explicit
allow-list. ``*``, ``null``, missing or malformed origins are never allowed.
"""

from __future__ import annotations

from urllib.parse import urlsplit

_DEFAULT_PORTS = {"http": 80, "https": 443}


def normalize_origin(value: str | None) -> str | None:
    """Return ``scheme://host:port`` (lower-case, explicit port) or None if invalid."""
    if not value or len(value) > 256 or value.strip() != value:
        return None
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        return None
    scheme = parts.scheme.lower()
    if scheme not in _DEFAULT_PORTS or not parts.hostname:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    if parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = parts.hostname.lower()
    if "*" in host:
        return None
    if ":" in host:  # IPv6 literal
        host = f"[{host}]"
    return f"{scheme}://{host}:{port or _DEFAULT_PORTS[scheme]}"


def build_allowlist(origins: list[str]) -> frozenset[str]:
    """Normalize configured origins; configuration errors fail loudly at startup."""
    allowed = set()
    for origin in origins:
        normalized = normalize_origin(origin)
        if normalized is None:
            raise ValueError(f"invalid origin in configuration: {origin!r} (wildcards are not allowed)")
        allowed.add(normalized)
    return frozenset(allowed)


def origin_allowed(value: str | None, allowlist: frozenset[str]) -> bool:
    normalized = normalize_origin(value)
    return normalized is not None and normalized in allowlist
