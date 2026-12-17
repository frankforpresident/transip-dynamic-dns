"""Tests for WAN lookup and TransIP DNS updates."""

from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from transip.exceptions import TransIPHTTPError

from transip_ddns.config import Config, DnsEntryConfig, DomainConfig, TransIPConfig
from transip_ddns.updater import (
    DEFAULT_WAN_TIMEOUT,
    MAX_WAN_RESPONSE_BYTES,
    UpdaterError,
    get_wan_ip,
    update_dns,
)


def _make_config(
    *,
    global_key: bool = False,
    entries: tuple[DnsEntryConfig, ...] = (DnsEntryConfig(name="@", type="A"),),
    wan_check_url: str = "https://icanhazip.com",
) -> Config:
    return Config(
        transip=TransIPConfig(
            login="example-user",
            private_key_path="/secrets/private.key",
            private_key="FAKE-KEY",
            global_key=global_key,
        ),
        domains=(DomainConfig(domain="example.com", dns_entries=entries),),
        wan_check_url=wan_check_url,
    )


def _mock_wan_response(
    monkeypatch: pytest.MonkeyPatch,
    body: str | bytes | list[bytes],
    status_code: int = 200,
) -> MagicMock:
    response = MagicMock()
    response.__enter__.return_value = response
    response.__exit__.return_value = None
    response.status_code = status_code
    if isinstance(body, list):
        chunks = body
    elif isinstance(body, bytes):
        chunks = [body]
    else:
        chunks = [body.encode("utf-8")]
    response.iter_content.return_value = iter(chunks)
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"{status_code} Error")
    else:
        response.raise_for_status.return_value = None
    mock_get = MagicMock(return_value=response)
    monkeypatch.setattr("transip_ddns.updater.requests.get", mock_get)
    return mock_get


def _make_record(name: str, record_type: str, content: str, expire: int = 300) -> SimpleNamespace:
    return SimpleNamespace(name=name, type=record_type, content=content, expire=expire)


def test_get_wan_ip_strips_and_uses_safe_request_options(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_get = _mock_wan_response(monkeypatch, "  93.184.216.34\n")
    err = StringIO()

    ip = get_wan_ip("https://icanhazip.com", err=err)

    assert ip == "93.184.216.34"
    assert err.getvalue() == ""
    mock_get.assert_called_once_with(
        "https://icanhazip.com",
        timeout=DEFAULT_WAN_TIMEOUT,
        stream=True,
        allow_redirects=False,
    )


def test_get_wan_ip_warns_on_http_url(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    err = StringIO()

    ip = get_wan_ip("http://icanhazip.com", err=err)

    assert ip == "93.184.216.34"
    assert "insecure HTTP" in err.getvalue()


@pytest.mark.parametrize("status_code", [301, 302, 307, 308])
def test_get_wan_ip_rejects_redirects(monkeypatch: pytest.MonkeyPatch, status_code: int) -> None:
    _mock_wan_response(monkeypatch, "", status_code=status_code)

    with pytest.raises(UpdaterError, match=f"redirected.*HTTP {status_code}"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


def test_get_wan_ip_rejects_oversized_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, [b"9" * 150, b"9" * 150])

    with pytest.raises(UpdaterError, match=f"exceeded {MAX_WAN_RESPONSE_BYTES} bytes"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


def test_get_wan_ip_rejects_non_utf8_response(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, b"\xff\xfe\x80")

    with pytest.raises(UpdaterError, match="non-UTF-8"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


@pytest.mark.parametrize(
    "bad_body",
    [
        "",
        "<html>502 Bad Gateway</html>",
        "2001:db8::1",
        "999.999.999.999",
        "93.184.216.34\n93.184.216.35",
    ],
)
def test_get_wan_ip_rejects_invalid_ipv4(monkeypatch: pytest.MonkeyPatch, bad_body: str) -> None:
    _mock_wan_response(monkeypatch, bad_body)

    with pytest.raises(UpdaterError, match="Invalid IPv4 address"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


@pytest.mark.parametrize(
    "non_public_ip",
    [
        "10.0.0.1",
        "127.0.0.1",
        "169.254.1.1",
        "172.16.0.1",
        "192.168.1.1",
        "0.0.0.0",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "192.0.2.1",
        "198.51.100.1",
        "203.0.113.10",
    ],
)
def test_get_wan_ip_rejects_non_public_ipv4(
    monkeypatch: pytest.MonkeyPatch, non_public_ip: str
) -> None:
    _mock_wan_response(monkeypatch, f"{non_public_ip}\n")

    with pytest.raises(UpdaterError, match="Non-public IPv4 address"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


def test_get_wan_ip_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "transip_ddns.updater.requests.get",
        MagicMock(side_effect=requests.Timeout("timed out")),
    )

    with pytest.raises(UpdaterError, match="WAN IP lookup failed"):
        get_wan_ip("https://icanhazip.com", err=StringIO())


def test_update_dns_unchanged_record(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("@", "A", "93.184.216.34", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    out = StringIO()
    updated = update_dns(_make_config(), out=out, err=StringIO())

    assert updated == 0
    client.domains.get.assert_called_once_with("example.com")
    domain.dns.update.assert_not_called()
    assert "Unchanged example.com @ A: 93.184.216.34" in out.getvalue()


def test_update_dns_changed_record_updates_once_and_fetches_domain_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.35\n")
    domain = MagicMock()
    domain.dns.list.return_value = [
        _make_record("@", "A", "93.184.216.34", expire=3600),
        _make_record("www", "CNAME", "@", expire=3600),
    ]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    cfg = _make_config(
        entries=(
            DnsEntryConfig(name="@", type="A"),
            DnsEntryConfig(name="www", type="CNAME"),
        )
    )
    out = StringIO()
    updated = update_dns(cfg, out=out, err=StringIO())

    assert updated == 1
    client.domains.get.assert_called_once_with("example.com")
    domain.dns.update.assert_called_once_with(
        {
            "name": "@",
            "expire": 3600,
            "type": "A",
            "content": "93.184.216.35",
        }
    )
    assert "Updated example.com @ A: 93.184.216.34 -> 93.184.216.35" in out.getvalue()
    assert "Skipping example.com www (CNAME)" in out.getvalue()


def test_update_dns_missing_a_record_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("other", "A", "93.184.216.34", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", MagicMock(return_value=client))

    with pytest.raises(
        UpdaterError,
        match="No matching A record '@' found for domain 'example.com'",
    ):
        update_dns(_make_config(), out=StringIO(), err=StringIO())

    domain.dns.update.assert_not_called()


def test_update_dns_zero_a_records_checked_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("www", "CNAME", "@", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", MagicMock(return_value=client))

    cfg = _make_config(entries=(DnsEntryConfig(name="www", type="CNAME"),))

    with pytest.raises(UpdaterError, match="No A records were checked"):
        update_dns(cfg, out=StringIO(), err=StringIO())

    domain.dns.update.assert_not_called()


@pytest.mark.parametrize("global_key", [False, True])
def test_global_key_passed_to_transip_client(
    monkeypatch: pytest.MonkeyPatch, global_key: bool
) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("@", "A", "93.184.216.34")]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    update_dns(_make_config(global_key=global_key), out=StringIO(), err=StringIO())

    mock_transip.assert_called_once_with(
        "example-user",
        private_key="FAKE-KEY",
        global_key=global_key,
    )


def test_invalid_wan_does_not_call_transip(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "not-an-ip")
    mock_transip = MagicMock()
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    with pytest.raises(UpdaterError, match="Invalid IPv4 address"):
        update_dns(_make_config(), out=StringIO(), err=StringIO())

    mock_transip.assert_not_called()


def test_transip_401_raises_updater_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    monkeypatch.setattr(
        "transip_ddns.updater.transip.TransIP",
        MagicMock(
            side_effect=TransIPHTTPError(
                message="Remote IP is not authorized for this request",
                response_code=401,
            )
        ),
    )

    with pytest.raises(UpdaterError, match="401: Remote IP is not authorized for this request"):
        update_dns(_make_config(), out=StringIO(), err=StringIO())
