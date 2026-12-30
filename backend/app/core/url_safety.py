"""Shared outbound URL validation and SSRF protection utilities."""

import ipaddress
import socket
from urllib.parse import urlparse


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_private: bool) -> bool:
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
        return True
    if not allow_private and (ip.is_private or ip.is_loopback):
        return True
    return False


def is_local_url(url: str) -> bool:
    """Accurately determine whether a URL targets loopback or RFC1918/ULA private space."""
    try:
        parsed = urlparse((url or "").strip())
        host = (parsed.hostname or "").lower()
    except Exception:
        return False
    if not host:
        return False
    if host in {"localhost", "host.docker.internal"} or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return False


def validate_outbound_url(
    url: str,
    *,
    allow_private: bool = True,
    allow_http: bool = True,
    resolve_dns: bool = True,
) -> str:
    """Validate an outbound HTTP(S) URL against scheme and IP-range SSRF rules.

    Always blocks link-local (including cloud metadata 169.254.169.254),
    unspecified, multicast, and reserved addresses. When ``allow_private=False``,
    also blocks loopback and RFC1918/ULA private ranges.
    """
    raw = (url or "").strip()
    if not raw or any(ch in raw for ch in ("\r", "\n", "\x00")):
        raise ValueError("Invalid URL.")
    parsed = urlparse(raw)
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if parsed.scheme.lower() not in allowed_schemes or not parsed.hostname:
        raise ValueError(
            f"Invalid URL scheme or host. Allowed schemes: {sorted(allowed_schemes)}."
        )
    if parsed.username or parsed.password:
        raise ValueError("URLs must not embed plaintext credentials.")

    host = parsed.hostname.strip().lower()
    # Direct IP literal check
    try:
        ip = ipaddress.ip_address(host)
        if _is_blocked_ip(ip, allow_private=allow_private):
            raise ValueError(f"Target IP address '{host}' is blocked by security policy.")
        return raw
    except ValueError as exc:
        if "blocked by security policy" in str(exc):
            raise

    # Check obvious metadata hostname
    if host in {"metadata.google.internal", "metadata.internal"}:
        raise ValueError(f"Target host '{host}' is blocked by security policy.")

    if not allow_private and host in {"localhost", "host.docker.internal"}:
        raise ValueError(f"Loopback/internal host '{host}' is blocked by security policy.")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror:
            # DNS may be unavailable in isolated/offline environments; do not block if
            # private targets are allowed, fail closed when external-only policy applies.
            if not allow_private:
                raise ValueError(f"Unable to resolve external hostname '{host}'.")
            return raw
        for info in infos:
            addr_str = info[4][0]
            try:
                resolved_ip = ipaddress.ip_address(addr_str)
            except ValueError:
                continue
            if _is_blocked_ip(resolved_ip, allow_private=allow_private):
                raise ValueError(
                    f"Hostname '{host}' resolves to blocked IP address '{addr_str}'."
                )

    return raw
