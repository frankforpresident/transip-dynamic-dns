"""Tests for WAN lookup and TransIP DNS updates."""

from io import StringIO
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import pytest
import requests
from transip.exceptions import TransIPHTTPError

from transip_ddns.config import Config, DnsEntryConfig, DomainConfig, TransIPConfig
from transip_ddns.updater import (
    DEFAULT_TRANSIP_TIMEOUT,
    DEFAULT_WAN_TIMEOUT,
    MAX_WAN_RESPONSE_BYTES,
    UpdaterError,
    _TimedTransIP,
    _TimeoutHTTPAdapter,
    create_transip_client,
    get_wan_ip,
    update_dns,
)


def _make_config(
    *,
    global_key: bool = False,
    entries: tuple[DnsEntryConfig, ...] = (DnsEntryConfig(name="@", type="A"),),
    domains: tuple[DomainConfig, ...] | None = None,
    wan_check_url: str = "https://icanhazip.com",
) -> Config:
    return Config(
        transip=TransIPConfig(
            login="example-user",
            private_key_path="/secrets/private.key",
            private_key="FAKE-KEY",
            global_key=global_key,
        ),
        domains=domains or (DomainConfig(domain="example.com", dns_entries=entries),),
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


def _make_json_response(status_code: int, payload: dict) -> requests.Response:
    response = requests.Response()
    response.status_code = status_code
    response._content = json.dumps(payload).encode("utf-8")
    response.headers["Content-Type"] = "application/json"
    return response


def _generate_throwaway_rsa_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")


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


def test_timed_transip_enforces_timeout_on_auth_and_api_calls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pem = _generate_throwaway_rsa_pem()
    observed: list[tuple[str | None, str | None, object]] = []

    def fake_super_send(self, request, *, timeout=None, **kwargs):
        observed.append((request.method, request.url, timeout))
        if request.url == "https://api.transip.nl/v6/auth":
            return _make_json_response(201, {"token": "fake-jwt-token"})
        if request.url == "https://api.transip.nl/v6/domains/example.com":
            return _make_json_response(200, {"domain": {"name": "example.com"}})
        if request.url == "https://api.transip.nl/v6/domains/example.com/dns":
            return _make_json_response(
                200,
                {
                    "dnsEntries": [
                        {
                            "name": "@",
                            "expire": 300,
                            "type": "A",
                            "content": "93.184.216.34",
                        }
                    ]
                },
            )
        raise AssertionError(f"Unexpected URL: {request.url}")

    monkeypatch.setattr("requests.adapters.HTTPAdapter.send", fake_super_send)

    client = create_transip_client(
        TransIPConfig(
            login="example-user",
            private_key_path="/secrets/private.key",
            private_key=pem,
            global_key=True,
        )
    )
    assert isinstance(client, _TimedTransIP)
    records = client.domains.get("example.com").dns.list()

    assert len(records) == 1
    assert records[0].content == "93.184.216.34"
    assert observed == [
        ("POST", "https://api.transip.nl/v6/auth", DEFAULT_TRANSIP_TIMEOUT),
        ("GET", "https://api.transip.nl/v6/domains/example.com", DEFAULT_TRANSIP_TIMEOUT),
        ("GET", "https://api.transip.nl/v6/domains/example.com/dns", DEFAULT_TRANSIP_TIMEOUT),
    ]


def test_timeout_http_adapter_preserves_explicit_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[object] = []

    def fake_super_send(self, request, *, timeout=None, **kwargs):
        captured.append(timeout)
        return _make_json_response(200, {})

    monkeypatch.setattr("requests.adapters.HTTPAdapter.send", fake_super_send)

    adapter = _TimeoutHTTPAdapter(timeout=30.0)
    req = requests.Request("GET", "https://api.transip.nl/v6/test").prepare()
    adapter.send(req)
    adapter.send(req, timeout=5.0)

    assert captured == [30.0, 5.0]


def test_update_dns_unchanged_record(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("@", "A", "93.184.216.34", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    mock_transip = MagicMock(return_value=client)
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", mock_transip)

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
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", mock_transip)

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
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

    with pytest.raises(
        UpdaterError,
        match="No matching A record '@' found for domain 'example.com'",
    ):
        update_dns(_make_config(), out=StringIO(), err=StringIO())

    domain.dns.update.assert_not_called()


def test_update_dns_missing_entry_does_not_stop_other_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.35\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("home", "A", "93.184.216.34", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

    cfg = _make_config(
        entries=(
            DnsEntryConfig(name="missing", type="A"),
            DnsEntryConfig(name="home", type="A"),
        )
    )
    out = StringIO()

    with pytest.raises(
        UpdaterError,
        match="No matching A record 'missing' found for domain 'example.com'",
    ):
        update_dns(cfg, out=out, err=StringIO())

    domain.dns.update.assert_called_once_with(
        {
            "name": "home",
            "expire": 300,
            "type": "A",
            "content": "93.184.216.35",
        }
    )
    assert "Updated example.com home A: 93.184.216.34 -> 93.184.216.35" in out.getvalue()


def test_update_dns_bad_domain_does_not_stop_other_domains(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.35\n")
    good_domain = MagicMock()
    good_domain.dns.list.return_value = [_make_record("@", "A", "93.184.216.34", expire=300)]

    def fake_get(name: str):
        if name == "bad.example.com":
            raise TransIPHTTPError(message="Domain not found", response_code=404)
        return good_domain

    client = MagicMock()
    client.domains.get.side_effect = fake_get
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

    cfg = _make_config(
        domains=(
            DomainConfig(
                domain="bad.example.com",
                dns_entries=(DnsEntryConfig(name="@", type="A"),),
            ),
            DomainConfig(
                domain="good.example.com",
                dns_entries=(DnsEntryConfig(name="@", type="A"),),
            ),
        )
    )

    with pytest.raises(UpdaterError, match="bad.example.com.*404: Domain not found"):
        update_dns(cfg, out=StringIO(), err=StringIO())

    good_domain.dns.update.assert_called_once_with(
        {
            "name": "@",
            "expire": 300,
            "type": "A",
            "content": "93.184.216.35",
        }
    )


def test_update_dns_update_error_does_not_stop_other_entries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.35\n")
    domain = MagicMock()
    domain.dns.list.return_value = [
        _make_record("first", "A", "93.184.216.34", expire=300),
        _make_record("second", "A", "93.184.216.34", expire=300),
    ]

    def fake_update(data: dict) -> None:
        if data["name"] == "first":
            raise TransIPHTTPError(message="Internal error", response_code=500)

    domain.dns.update.side_effect = fake_update
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

    cfg = _make_config(
        entries=(
            DnsEntryConfig(name="first", type="A"),
            DnsEntryConfig(name="second", type="A"),
        )
    )

    with pytest.raises(UpdaterError, match="first.example.com.*500: Internal error"):
        update_dns(cfg, out=StringIO(), err=StringIO())

    assert domain.dns.update.call_count == 2


def test_update_dns_collects_multiple_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = []
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

    cfg = _make_config(
        entries=(
            DnsEntryConfig(name="alpha", type="A"),
            DnsEntryConfig(name="beta", type="A"),
        )
    )

    with pytest.raises(UpdaterError) as exc_info:
        update_dns(cfg, out=StringIO(), err=StringIO())

    msg = str(exc_info.value)
    assert "'alpha'" in msg
    assert "'beta'" in msg


def test_update_dns_zero_a_records_checked_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    domain = MagicMock()
    domain.dns.list.return_value = [_make_record("www", "CNAME", "@", expire=300)]
    client = MagicMock()
    client.domains.get.return_value = domain
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", MagicMock(return_value=client))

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
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", mock_transip)

    update_dns(_make_config(global_key=global_key), out=StringIO(), err=StringIO())

    mock_transip.assert_called_once_with(
        "example-user",
        private_key="FAKE-KEY",
        global_key=global_key,
        timeout=DEFAULT_TRANSIP_TIMEOUT,
    )


def test_invalid_wan_does_not_call_transip(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "not-an-ip")
    mock_transip = MagicMock()
    monkeypatch.setattr("transip_ddns.updater._TimedTransIP", mock_transip)

    with pytest.raises(UpdaterError, match="Invalid IPv4 address"):
        update_dns(_make_config(), out=StringIO(), err=StringIO())

    mock_transip.assert_not_called()


def test_transip_401_raises_updater_error(monkeypatch: pytest.MonkeyPatch) -> None:
    _mock_wan_response(monkeypatch, "93.184.216.34\n")
    monkeypatch.setattr(
        "transip_ddns.updater._TimedTransIP",
        MagicMock(
            side_effect=TransIPHTTPError(
                message="Remote IP is not authorized for this request",
                response_code=401,
            )
        ),
    )

    with pytest.raises(UpdaterError, match="401: Remote IP is not authorized for this request"):
        update_dns(_make_config(), out=StringIO(), err=StringIO())
