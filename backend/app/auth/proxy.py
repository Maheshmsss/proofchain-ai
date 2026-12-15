import ipaddress
import socket
import threading
import time

from backend.app.core.config import get_trusted_proxy_hosts


_CACHE_TTL_SECONDS = 30.0
_cache_lock = threading.Lock()
_resolved_hosts: dict[str, tuple[float, tuple[str, ...]]] = {}


def normalize_ip(value: str | None) -> str | None:
    """Return a canonical IP address string, or None for unusable input."""
    if not value:
        return None
    candidate = value.strip()
    if not candidate:
        return None
    if candidate.startswith("[") and "]" in candidate:
        candidate = candidate[1 : candidate.index("]")]
    elif candidate.count(":") == 1 and "." in candidate:
        # IPv4 with a port (the edge uses bare IPs, but tolerate proxies that
        # append one).
        candidate = candidate.rsplit(":", 1)[0]
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _resolve_host(host: str) -> tuple[str, ...]:
    now = time.monotonic()
    with _cache_lock:
        cached = _resolved_hosts.get(host)
        if cached is not None and now - cached[0] < _CACHE_TTL_SECONDS:
            return cached[1]
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        addresses: tuple[str, ...] = ()
    else:
        addresses = tuple(
            sorted({info[4][0] for info in infos if info and info[4]})
        )
    with _cache_lock:
        _resolved_hosts[host] = (now, addresses)
    return addresses


def clear_proxy_cache() -> None:
    """Clear the resolved-host cache (used by tests)."""
    with _cache_lock:
        _resolved_hosts.clear()


def is_trusted_proxy(peer_host: str | None) -> bool:
    """Return True when the direct peer is a configured trusted proxy.

    Entries may be exact IP addresses, CIDR networks, ``*``, or Docker
    service names. Service names are resolved through the container DNS and
    cached briefly so a proxy restart with a new address is picked up without
    a backend restart.
    """
    if not peer_host:
        return False
    peer_ip = normalize_ip(peer_host)
    for entry in get_trusted_proxy_hosts():
        if entry == "*":
            return True
        if "/" in entry:
            try:
                network = ipaddress.ip_network(entry, strict=False)
            except ValueError:
                continue
            if peer_ip is not None:
                try:
                    if ipaddress.ip_address(peer_ip) in network:
                        return True
                except ValueError:
                    continue
            continue
        entry_ip = normalize_ip(entry)
        if entry_ip is not None:
            if peer_ip == entry_ip:
                return True
            continue
        if peer_host == entry:
            return True
        if peer_ip is not None and peer_ip in _resolve_host(entry):
            return True
    return False
