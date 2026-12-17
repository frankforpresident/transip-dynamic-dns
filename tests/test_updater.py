"""Tests for WAN lookup and TransIP DNS updates."""

from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests
from transip.exceptions import TransIPHTTPError

from transip_ddns.config import Config, DnsEntryConfig, DomainConfig, TransIPConfig
from transip_ddns.updater import DEFAULT_WAN_TIMEOUT, UpdaterError, get_wan_ip, update_dns


def _make_config(
    *,
    global_key: bool = False,
    entries: tuple[DnsEntryConfig, ...] = (DnsEntryConfig(name="@", type="A"),),
) -> Config:
    return Config(
        transip=TransIPConfig(
            login="example-user",
            private_key_path="/secrets/private.key",
            private_key="FAKE-KEY",
            global_key=global_key,
        ),
        domains=(DomainConfig(domain="example.com", dns_entries=entries),),
        wan_check_url="https://icanhazip.com",
    )


def _mock_wan_response(
    monkeypatch: pytest.MonkeyPatch, text: str, status_code: int = 200
) -> MagicMock:
    response = MagicMock()
    response.text = text
    response.status_code = status_code
    if status_code >= 400:
        response.raise_for_status.side_effect = requests.HTTPError(f"{status_code} Error")
    else:
        response.raise_for_status.return_value = None
    mock_get = MagicMock(return_value=response)
    monkeypatch.setattr("transip_ddns.updater.requests.get", mock_get)
    return mock_get


def _make_record(name: str, record_type: str, content: str, expire: int = 300) -> SimpleNamespace:
    return SimpleNamespace(name=name, type=record_type, content=content, expire=expire)


def test_get_wan_ip_strips_and_uses_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    mock_get = _mock_wan_response(monkeypatch, "  203.0.113.10\n")

    ip = get_wan_ip("https://icanhazip.com")

    assert ip == "203.0.113.10"
    mock_get.assert_called_once_with("https://icanhazip.com", timeout=DEFAULT_WAN_TIMEOUT)


@pytest.mark.parametrize(
    "bad_body",
    [
        "",
        "<html>502 Bad Gateway</html>",
        "2001:db8::1",
        "999.999.999.999",
        "203.0.113.10\n203.0.113.11",
    ],
)
def test_get_wan_ip_rejects_invalid_ipv4(monkeypatch: pytest.MonkeyPatch, bad_body: str) -> None:
    _mock_wan_response(monkeypatch, bad_body)

    with pytest.raises(UpdaterError, match="Invalid IPv4 address"):
        get_wan_ip("https://icanhazip.com")


def test_get_wan_ip_network_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "transip_ddns.updater.requests.get",
        MagicMock(side_effect=requests.Timeout("timed out")),
    )

    with pytest.raises(UpdaterError, match="WAN IP lookup failed"):
        get_wan_ip("https://icanhazip.com")


def test_update_dns_unchanged_record(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "203.0.113.10\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("@", "A", "203.0.113.10", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    out = StringIO()
    updated = update_dns(_make_config(), out=out)

    assert updated == 0
    client.domains.get.assert_called_once_with("example.com")
    domain.dns.update.assert_not_called()
    assert "Unchanged example.com @ A: 203.0.113.10" in out.getvalue()


def test_update_dns_changed_record_updates_once_and_fetches_domain_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wan_response(monkeypatch, "203.0.113.42\n")
    domain = MagicMock()
    domain.dns.list.return_value = [
        _make_record("@", "A", "198.51.100.5", expire=3600),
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
    updated = update_dns(cfg, out=out)

    assert updated == 1
    client.domains.get.assert_called_once_with("example.com")
    domain.dns.update.assert_called_once_with(
        {
            "name": "@",
            "expire": 3600,
            "type": "A",
            "content": "203.0.113.42",
        }
    )
    assert "Updated example.com @ A: 198.51.100.5 -> 203.0.113.42" in out.getvalue()
    assert "Skipping example.com www (CNAME)" in out.getvalue()


@pytest.mark.parametrize("global_key", [False, True])
def test_global_key_passed_to_transip_client(
    monkeypatch: pytest.MonkeyPatch, global_key: bool
) -> None:
    _mock_wan_response(monkeypatch, "203.0.113.10\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("@", "A", "203.0.113.10")]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater.transip.TransIP", mock_transip)

    update_dns(_make_config(global_key=global_key), out=StringIO())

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
        update_dns(_make_config(), out=StringIO())

    mock_transip.assert_not_called()


def test_transip_401_raises_updater_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "203.0.113.10\n")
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
        update_dns(_make_config(), out=StringIO())
