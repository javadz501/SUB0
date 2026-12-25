import socket

import pytest

from requests import Request
import url_security
from url_security import (PinnedHTTPSAdapter, UnsafeURLError, resolve_public_addresses, safe_url_label, validate_public_endpoint, validate_public_https_url)


def _dns_record(address):
    return (
        socket.AF_INET6 if ":" in address else socket.AF_INET,
        socket.SOCK_STREAM,
        6,
        "",
        (address, 443, 0, 0) if ":" in address else (address, 443),
    )


def test_accepts_public_https_hostname(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_record("1.1.1.1")],
    )

    assert validate_public_https_url("https://feeds.example.org/config.txt") == (
        "https://feeds.example.org/config.txt"
    )


@pytest.mark.parametrize(
    "url",
    [
        "http://feeds.example.org/config.txt",
        "https://user:password@feeds.example.org/config.txt",
        "https://feeds.example.org:8443/config.txt",
        "https://localhost/config.txt",
        "https://service.local/config.txt",
        "https://127.0.0.1/config.txt",
        "https://[::1]/config.txt",
    ],
)
def test_rejects_unsafe_url_shapes(url):
    with pytest.raises(UnsafeURLError):
        validate_public_https_url(url)


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.0.0.8"],
        ["169.254.169.254"],
        ["::1"],
        ["fc00::1"],
        ["1.1.1.1", "192.168.1.10"],
    ],
)
def test_rejects_private_or_mixed_dns_answers(monkeypatch, addresses):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [_dns_record(address) for address in addresses],
    )

    with pytest.raises(UnsafeURLError):
        validate_public_https_url("https://feeds.example.org/config.txt")


def test_rejects_unresolvable_hostname(monkeypatch):
    def fail_resolution(*args, **kwargs):
        raise socket.gaierror("name resolution failed")

    monkeypatch.setattr(socket, "getaddrinfo", fail_resolution)

    with pytest.raises(UnsafeURLError):
        validate_public_https_url("https://feeds.example.org/config.txt")



def test_strips_url_fragment_without_rejecting_source(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [_dns_record("1.1.1.1")])
    assert validate_public_https_url("https://feeds.example.org/config.txt#source-label") == "https://feeds.example.org/config.txt"


def test_resolve_public_addresses_returns_normalized_public_ips(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [_dns_record("1.1.1.1"), _dns_record("2606:4700:4700::1111")])
    assert resolve_public_addresses("feeds.example.org", 443) == ("1.1.1.1", "2606:4700:4700::1111")


def test_validate_public_endpoint_rejects_invalid_port():
    with pytest.raises(UnsafeURLError):
        validate_public_endpoint("1.1.1.1", 70000)


def test_https_adapter_pins_resolved_ip(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [_dns_record("1.1.1.1")])
    adapter = PinnedHTTPSAdapter()
    request = Request("GET", "https://feeds.example.org/config.txt").prepare()
    try:
        pool = adapter.get_connection_with_tls_context(request, verify=True, proxies={}, cert=None)
        assert pool.conn_kw["pinned_ips"] == ("1.1.1.1",)
        assert pool.host == "feeds.example.org"
    finally:
        adapter.close()


def test_https_adapter_rejects_non_loopback_proxy():
    adapter = PinnedHTTPSAdapter()
    request = Request("GET", "https://feeds.example.org/config.txt").prepare()
    try:
        with pytest.raises(UnsafeURLError):
            adapter.get_connection_with_tls_context(request, verify=True, proxies={"https": "http://192.168.1.10:8080"}, cert=None)
    finally:
        adapter.close()



def test_pinned_connection_dials_only_the_validated_ip(monkeypatch):
    attempted = []
    sentinel = object()

    def fake_connect(address, *args, **kwargs):
        attempted.append(address)
        return sentinel

    monkeypatch.setattr(url_security, "create_connection", fake_connect)
    connection = url_security.PinnedHTTPSConnection(
        host="origin.example.org",
        port=443,
        timeout=2,
        pinned_ips=("1.1.1.1",),
    )

    assert connection._new_conn() is sentinel
    assert attempted == [("1.1.1.1", 443)]



def test_safe_url_label_redacts_credentials_path_query_and_fragment():
    label = safe_url_label(
        "https://user:secret@api.example.org:8443/private/path?token=hidden#fragment"
    )

    assert label == "https://api.example.org:8443"
    assert "user" not in label
    assert "secret" not in label
    assert "private" not in label
    assert "token" not in label
    assert "hidden" not in label


def test_safe_url_label_handles_ipv6_and_invalid_urls():
    assert safe_url_label("https://[2606:4700:4700::1111]:443/path?key=value") == (
        "https://[2606:4700:4700::1111]:443"
    )
    assert safe_url_label("not a url") == "<invalid-url>"
