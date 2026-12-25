"""Outbound URL validation and DNS-pinned HTTPS transport for untrusted sources."""

import ipaddress
import socket
import threading
from functools import lru_cache
from collections import OrderedDict
from urllib.parse import urlsplit, urlunsplit

from requests.adapters import HTTPAdapter
from requests.utils import select_proxy
from urllib3.connection import HTTPSConnection
from urllib3.connectionpool import HTTPSConnectionPool
from urllib3.exceptions import NewConnectionError
from urllib3.util.connection import create_connection


_RESERVED_HOSTS = {"localhost", "local", "localdomain", "internal", "test", "invalid", "example", "home.arpa", "onion"}
_RESERVED_SUFFIXES = (
    ".localhost", ".local", ".localdomain", ".internal", ".test",
    ".invalid", ".example", ".home.arpa", ".onion",
)


class UnsafeURLError(ValueError):
    """Raised when an outbound destination violates the network policy."""


def _normalize_host(host: str) -> str:
    if not isinstance(host, str) or not host or any(char.isspace() or ord(char) < 32 for char in host):
        raise UnsafeURLError("Invalid hostname")
    host = host.strip().strip("[]")
    if "%" in host:
        raise UnsafeURLError("Scoped IP addresses are not allowed")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        try:
            normalized = host.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError as exc:
            raise UnsafeURLError("Invalid internationalized hostname") from exc
        if not normalized or normalized in _RESERVED_HOSTS or normalized.endswith(_RESERVED_SUFFIXES):
            raise UnsafeURLError("Local or reserved hostnames are not allowed")
        return normalized


def safe_url_label(url: str) -> str:
    """Return only the origin of a URL, omitting credentials, path, query, and fragment."""
    try:
        parsed = urlsplit(str(url))
        if not parsed.hostname:
            return "<invalid-url>"
        host = _normalize_host(parsed.hostname)
        host_label = f"[{host}]" if ":" in host else host
        if parsed.port is not None:
            host_label = f"{host_label}:{parsed.port}"
        scheme = parsed.scheme.lower() or "unknown"
        return f"{scheme}://{host_label}"
    except (TypeError, ValueError, UnsafeURLError):
        return "<invalid-url>"


def resolve_public_addresses(host: str, port: int = 443) -> tuple[str, ...]:
    """Resolve a host and reject the entire answer set if any address is non-public."""
    normalized = _normalize_host(host)
    try:
        literal = ipaddress.ip_address(normalized)
    except ValueError:
        literal = None

    if literal is not None:
        addresses = [literal]
    else:
        try:
            records = socket.getaddrinfo(normalized, port, type=socket.SOCK_STREAM)
            addresses = [
                ipaddress.ip_address(record[4][0].split("%", 1)[0])
                for record in records
            ]
        except (OSError, ValueError) as exc:
            raise UnsafeURLError("Hostname could not be resolved safely") from exc

    if not addresses:
        raise UnsafeURLError("Hostname has no address records")

    public_addresses = []
    for address in addresses:
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global:
            raise UnsafeURLError("Host resolves to a non-public IP address")
        value = str(address)
        if value not in public_addresses:
            public_addresses.append(value)
    return tuple(public_addresses)


@lru_cache(maxsize=4096)
def validate_public_endpoint(host: str, port: int | str | None = None) -> tuple[str, ...]:
    """Validate a proxy endpoint and return its public, normalized IP addresses."""
    try:
        numeric_port = 443 if port is None else int(port)
    except (TypeError, ValueError) as exc:
        raise UnsafeURLError("Invalid endpoint port") from exc
    if not 1 <= numeric_port <= 65535:
        raise UnsafeURLError("Endpoint port is outside the valid range")
    return resolve_public_addresses(host, numeric_port)


def validate_public_https_url(url: str) -> str:
    """Validate HTTPS URL syntax and DNS answers; remove fragments before requesting."""
    if (
        not isinstance(url, str)
        or not url
        or url != url.strip()
        or "\\" in url
        or any(char.isspace() or ord(char) < 32 for char in url)
    ):
        raise UnsafeURLError("Invalid URL")
    try:
        parsed = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as exc:
        raise UnsafeURLError("Malformed URL") from exc
    if parsed.scheme.lower() != "https":
        raise UnsafeURLError("Only HTTPS sources are allowed")
    if not hostname or parsed.username is not None or parsed.password is not None:
        raise UnsafeURLError("URL host is missing or contains credentials")
    if port not in (None, 443):
        raise UnsafeURLError("Only the default HTTPS port is allowed")
    resolve_public_addresses(hostname, port or 443)
    return urlunsplit(("https", parsed.netloc, parsed.path, parsed.query, ""))


class PinnedHTTPSConnection(HTTPSConnection):
    """HTTPS connection that dials validated IPs while retaining hostname SNI and TLS checks."""

    def __init__(self, *args, pinned_ips=None, **kwargs):
        self._pinned_ips = tuple(pinned_ips or ())
        super().__init__(*args, **kwargs)

    def _new_conn(self):
        last_error = None
        for address in self._pinned_ips:
            try:
                return create_connection(
                    (address, self.port),
                    self.timeout,
                    source_address=self.source_address,
                    socket_options=self.socket_options,
                )
            except OSError as exc:
                last_error = exc
        if last_error is None:
            last_error = OSError("No pinned IP addresses available")
        raise NewConnectionError(
            self,
            f"Failed to connect to a validated address for {self.host}: {last_error}",
        ) from last_error


class PinnedHTTPSConnectionPool(HTTPSConnectionPool):
    ConnectionCls = PinnedHTTPSConnection


class PinnedHTTPSAdapter(HTTPAdapter):
    """Requests adapter with DNS pinning; only explicit loopback HTTP proxies are permitted."""

    def __init__(self, *args, **kwargs):
        self._pinned_pools = OrderedDict()
        self._pinned_pools_lock = threading.RLock()
        super().__init__(*args, **kwargs)

    def get_connection_with_tls_context(self, request, verify, proxies=None, cert=None):
        proxy = select_proxy(request.url, proxies)
        if proxy:
            parsed_proxy = urlsplit(proxy)
            try:
                proxy_ip = ipaddress.ip_address(parsed_proxy.hostname or "")
                proxy_port = parsed_proxy.port
            except ValueError as exc:
                raise UnsafeURLError("Only literal loopback proxy addresses are allowed") from exc
            if (
                parsed_proxy.scheme.lower() != "http"
                or not proxy_ip.is_loopback
                or proxy_port is None
                or parsed_proxy.username is not None
                or parsed_proxy.password is not None
                or parsed_proxy.path not in ("", "/")
                or parsed_proxy.query
                or parsed_proxy.fragment
            ):
                raise UnsafeURLError("Only unauthenticated loopback HTTP proxies are allowed")
            return super().get_connection_with_tls_context(request, verify, proxies, cert)

        parsed = urlsplit(request.url)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            raise UnsafeURLError("Pinned transport accepts HTTPS URLs only")
        port = parsed.port or 443
        if port != 443:
            raise UnsafeURLError("Only the default HTTPS port is allowed")
        normalized_host = _normalize_host(parsed.hostname)
        addresses = resolve_public_addresses(normalized_host, port)
        key = (normalized_host, port, addresses)
        with self._pinned_pools_lock:
            pool = self._pinned_pools.get(key)
            if pool is None:
                pool = PinnedHTTPSConnectionPool(
                    host=normalized_host,
                    port=port,
                    pinned_ips=addresses,
                    maxsize=self._pool_maxsize,
                    block=self._pool_block,
                )
                self._pinned_pools[key] = pool
            self._pinned_pools.move_to_end(key)
            while len(self._pinned_pools) > 64:
                _, expired = self._pinned_pools.popitem(last=False)
                expired.close()
        return pool

    def close(self):
        with self._pinned_pools_lock:
            for pool in self._pinned_pools.values():
                pool.close()
            self._pinned_pools.clear()
        super().close()
