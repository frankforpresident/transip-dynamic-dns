"""Tests for configuration loading and validation."""

import json
from pathlib import Path

import pytest

from transip_ddns.config import DEFAULT_WAN_CHECK_URL, ConfigError, load_config


def _write_key(tmp_path: Path, content: str = "FAKE-KEY-DATA\n") -> Path:
    key_path = tmp_path / "private.key"
    key_path.write_text(content, encoding="utf-8")
    return key_path


def _write_config(tmp_path: Path, data: object) -> Path:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(data), encoding="utf-8")
    return cfg_path


def _valid_raw_config(key_path: Path) -> dict:
    return {
        "transip": {
            "login": "example-user",
            "privateKeyPath": str(key_path),
        },
        "domainsToCheck": {
            "domains": [
                {
                    "domain": "example.com",
                    "dnsEntries": [
                        {"name": "@", "type": "A"},
                    ],
                }
            ]
        },
    }


def test_load_valid_minimal_config_defaults(tmp_path: Path) -> None:
    key_path = _write_key(tmp_path)
    cfg_path = _write_config(tmp_path, _valid_raw_config(key_path))

    cfg = load_config(cfg_path)

    assert cfg.transip.login == "example-user"
    assert cfg.transip.private_key_path == str(key_path)
    assert cfg.transip.private_key == "FAKE-KEY-DATA\n"
    assert cfg.transip.global_key is False
    assert cfg.wan_check_url == DEFAULT_WAN_CHECK_URL
    assert len(cfg.domains) == 1
    assert cfg.domains[0].domain == "example.com"
    assert cfg.domains[0].dns_entries[0].name == "@"
    assert cfg.domains[0].dns_entries[0].type == "A"
    assert "FAKE-KEY-DATA" not in repr(cfg.transip)


def test_load_config_accepts_global_key_and_ignores_legacy_keys(tmp_path: Path) -> None:
    key_path = _write_key(tmp_path)
    raw = _valid_raw_config(key_path)
    raw["transip"]["globalKey"] = True
    raw["wanCheckURL"] = "https://api.ipify.org"
    raw["logLocation"] = "./data/output.log"
    raw["logLevel"] = "info"
    raw["dnsCheckInterval"] = "30m"
    raw["domainsToCheck"]["domains"][0]["dnsEntries"][0]["expire"] = 300
    cfg_path = _write_config(tmp_path, raw)

    cfg = load_config(cfg_path)

    assert cfg.transip.global_key is True
    assert cfg.wan_check_url == "https://api.ipify.org"


def test_missing_config_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="Config file not found"):
        load_config(tmp_path / "does-not-exist.json")


def test_invalid_json(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text("{bad json", encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid JSON"):
        load_config(cfg_path)


def test_non_object_root(tmp_path: Path) -> None:
    cfg_path = _write_config(tmp_path, ["not", "an", "object"])

    with pytest.raises(ConfigError, match="Config root must be a JSON object"):
        load_config(cfg_path)


@pytest.mark.parametrize(
    ("mutator", "expected_error"),
    [
        (lambda d: d.pop("transip"), "Missing required config key: transip"),
        (
            lambda d: d["transip"].pop("login"),
            "Missing required config key: transip.login",
        ),
        (
            lambda d: d["transip"].__setitem__("login", ""),
            "Config key 'transip.login' must be a non-empty string",
        ),
        (
            lambda d: d["transip"].pop("privateKeyPath"),
            "Missing required config key: transip.privateKeyPath",
        ),
        (
            lambda d: d["transip"].__setitem__("globalKey", "true"),
            "Config key 'transip.globalKey' must be a boolean",
        ),
        (
            lambda d: d.pop("domainsToCheck"),
            "Missing required config key: domainsToCheck",
        ),
        (
            lambda d: d["domainsToCheck"].__setitem__("domains", []),
            "Config key 'domainsToCheck.domains' must be a non-empty list",
        ),
        (
            lambda d: d["domainsToCheck"]["domains"][0].__setitem__("dnsEntries", []),
            r"Config key 'domainsToCheck\.domains\[0\]\.dnsEntries' must be a non-empty list",
        ),
        (
            lambda d: d["domainsToCheck"]["domains"][0]["dnsEntries"][0].pop("type"),
            r"Missing required config key: domainsToCheck\.domains\[0\]\.dnsEntries\[0\]\.type",
        ),
        (
            lambda d: d.__setitem__("wanCheckURL", "ftp://example.com"),
            "Config key 'wanCheckURL' must start with http:// or https://",
        ),
    ],
)
def test_validation_errors(tmp_path: Path, mutator, expected_error: str) -> None:
    key_path = _write_key(tmp_path)
    raw = _valid_raw_config(key_path)
    mutator(raw)
    cfg_path = _write_config(tmp_path, raw)

    with pytest.raises(ConfigError, match=expected_error):
        load_config(cfg_path)


def test_missing_private_key_file(tmp_path: Path) -> None:
    raw = _valid_raw_config(tmp_path / "missing.key")
    cfg_path = _write_config(tmp_path, raw)

    with pytest.raises(ConfigError, match="Private key file not found"):
        load_config(cfg_path)


def test_empty_private_key_file(tmp_path: Path) -> None:
    key_path = _write_key(tmp_path, "   \n")
    cfg_path = _write_config(tmp_path, _valid_raw_config(key_path))

    with pytest.raises(ConfigError, match="Private key file is empty"):
        load_config(cfg_path)


def test_unreadable_private_key_file(tmp_path: Path) -> None:
    key_dir = tmp_path / "a-directory"
    key_dir.mkdir()
    cfg_path = _write_config(tmp_path, _valid_raw_config(key_dir))

    with pytest.raises(ConfigError, match="Cannot read private key file"):
        load_config(cfg_path)


def test_non_utf8_config_file(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_bytes(b"\xff\xfe\x00\x80")

    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_config(cfg_path)


def test_non_utf8_private_key_file(tmp_path: Path) -> None:
    key_path = tmp_path / "private.key"
    key_path.write_bytes(b"\xff\xfe\x00\x80")
    cfg_path = _write_config(tmp_path, _valid_raw_config(key_path))

    with pytest.raises(ConfigError, match="not valid UTF-8"):
        load_config(cfg_path)
