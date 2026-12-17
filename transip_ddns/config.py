"""Configuration loading and validation for transip-ddns."""

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH = "/data/config.json"
DEFAULT_WAN_CHECK_URL = "https://icanhazip.com"
CONFIG_ENV_VAR = "TRANSIP_DDNS_CONFIG"


class ConfigError(Exception):
    """Raised when configuration is missing, unreadable, or invalid."""


@dataclass(frozen=True)
class TransIPConfig:
    login: str
    private_key_path: str
    private_key: str = field(repr=False)
    global_key: bool = False


@dataclass(frozen=True)
class DnsEntryConfig:
    name: str
    type: str


@dataclass(frozen=True)
class DomainConfig:
    domain: str
    dns_entries: tuple[DnsEntryConfig, ...]


@dataclass(frozen=True)
class Config:
    transip: TransIPConfig
    domains: tuple[DomainConfig, ...]
    wan_check_url: str = DEFAULT_WAN_CHECK_URL


def _require_object(data: dict[str, Any], key: str, prefix: str = "") -> dict[str, Any]:
    path = f"{prefix}.{key}" if prefix else key
    if key not in data:
        raise ConfigError(f"Missing required config key: {path}")
    value = data[key]
    if not isinstance(value, dict):
        raise ConfigError(f"Config key '{path}' must be an object")
    return value


def _require_non_empty_str(data: dict[str, Any], key: str, prefix: str = "") -> str:
    path = f"{prefix}.{key}" if prefix else key
    if key not in data:
        raise ConfigError(f"Missing required config key: {path}")
    value = data[key]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"Config key '{path}' must be a non-empty string")
    return value.strip()


def _load_private_key(key_path: str) -> str:
    path = Path(key_path)
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"Private key file not found: {key_path}") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise ConfigError(f"Private key file '{key_path}' is not valid UTF-8") from exc
    except OSError as exc:
        raise ConfigError(
            f"Cannot read private key file '{key_path}': {exc.strerror or exc}"
        ) from exc
    if not content.strip():
        raise ConfigError(f"Private key file is empty: {key_path}")
    return content


def _parse_transip(raw: dict[str, Any]) -> TransIPConfig:
    section = _require_object(raw, "transip")
    login = _require_non_empty_str(section, "login", "transip")
    private_key_path = _require_non_empty_str(section, "privateKeyPath", "transip")

    global_key = section.get("globalKey", False)
    if not isinstance(global_key, bool):
        raise ConfigError("Config key 'transip.globalKey' must be a boolean")

    private_key = _load_private_key(private_key_path)
    return TransIPConfig(
        login=login,
        private_key_path=private_key_path,
        private_key=private_key,
        global_key=global_key,
    )


def _parse_domains(raw: dict[str, Any]) -> tuple[DomainConfig, ...]:
    section = _require_object(raw, "domainsToCheck")
    if "domains" not in section:
        raise ConfigError("Missing required config key: domainsToCheck.domains")
    raw_domains = section["domains"]
    if not isinstance(raw_domains, list) or not raw_domains:
        raise ConfigError("Config key 'domainsToCheck.domains' must be a non-empty list")

    domains: list[DomainConfig] = []
    for idx, item in enumerate(raw_domains):
        prefix = f"domainsToCheck.domains[{idx}]"
        if not isinstance(item, dict):
            raise ConfigError(f"Config key '{prefix}' must be an object")
        domain_name = _require_non_empty_str(item, "domain", prefix)

        if "dnsEntries" not in item:
            raise ConfigError(f"Missing required config key: {prefix}.dnsEntries")
        raw_entries = item["dnsEntries"]
        if not isinstance(raw_entries, list) or not raw_entries:
            raise ConfigError(f"Config key '{prefix}.dnsEntries' must be a non-empty list")

        entries: list[DnsEntryConfig] = []
        for entry_idx, raw_entry in enumerate(raw_entries):
            entry_prefix = f"{prefix}.dnsEntries[{entry_idx}]"
            if not isinstance(raw_entry, dict):
                raise ConfigError(f"Config key '{entry_prefix}' must be an object")
            entry_name = _require_non_empty_str(raw_entry, "name", entry_prefix)
            entry_type = _require_non_empty_str(raw_entry, "type", entry_prefix)
            entries.append(DnsEntryConfig(name=entry_name, type=entry_type))

        domains.append(DomainConfig(domain=domain_name, dns_entries=tuple(entries)))

    return tuple(domains)


def _parse_wan_check_url(raw: dict[str, Any]) -> str:
    if "wanCheckURL" not in raw:
        return DEFAULT_WAN_CHECK_URL
    value = raw["wanCheckURL"]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError("Config key 'wanCheckURL' must be a non-empty string")
    url = value.strip()
    if not url.startswith(("http://", "https://")):
        raise ConfigError("Config key 'wanCheckURL' must start with http:// or https://")
    return url


def load_config(config_path: str | Path) -> Config:
    """Load and validate a JSON configuration file."""
    path = Path(config_path)
    try:
        raw_text = path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise ConfigError(f"Config file not found: {config_path}") from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise ConfigError(f"Config file '{config_path}' is not valid UTF-8") from exc
    except OSError as exc:
        raise ConfigError(
            f"Cannot read config file '{config_path}': {exc.strerror or exc}"
        ) from exc

    try:
        raw = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in config file '{config_path}': {exc.msg}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object")

    transip_cfg = _parse_transip(raw)
    domains = _parse_domains(raw)
    wan_check_url = _parse_wan_check_url(raw)
    return Config(transip=transip_cfg, domains=domains, wan_check_url=wan_check_url)
