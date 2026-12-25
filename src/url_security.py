"""Outbound URL validation for untrusted subscription sources.

This module rejects non-HTTPS destinations and any hostname that resolves to
non-global IP space. DNS is checked immediately before each HTTP request and
redirect. Requests still performs its own DNS lookup, so this is a strong
preflight filter, not socket-level DNS pinning against a malicious rebinding
resolver.
"""

import ipaddress
import socket
from urllib.parse import urlsplit


class UnsafeURLError(ValueError):
    """Raised when an outbound URL violates the fetch policy."""


def validate_public_https_url(url: str) -> str:
    if not isinstance(url, str) or not url or any(ord(char) < 32 for char in url):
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
    if parsed.fragment:
        raise UnsafeURLError("URL fragments are not allowed")

    try:
        hostname = hostname.rstrip(".").encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise UnsafeURLError("Invalid internationalized hostname") from exc

    if not hostname or "%" in hostname:
        raise UnsafeURLError("Invalid hostname")
    if hostname == "localhost" or hostname.endswith(
        (".localhost", ".local", ".internal", ".test", ".invalid", ".example")
    ):
        raise UnsafeURLError("Local or reserved hostnames are not allowed")

    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None

    if literal is not None:
        addresses = [literal]
    else:
        try:
            records = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
            addresses = [ipaddress.ip_address(record[4][0].split("%", 1)[0]) for record in records]
        except (OSError, ValueError) as exc:
            raise UnsafeURLError("Hostname could not be resolved safely") from exc

    if not addresses:
        raise UnsafeURLError("Hostname has no address records")

    for address in addresses:
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        if not address.is_global:
            raise UnsafeURLError("Host resolves to a non-public IP address")

    return url
