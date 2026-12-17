"""WAN IP lookup and TransIP DNS record synchronization."""

import ipaddress
import sys
from typing import TextIO

import requests
import transip
from transip.exceptions import TransIPError

from transip_ddns.config import Config, TransIPConfig

DEFAULT_WAN_TIMEOUT = 15.0
MAX_WAN_RESPONSE_BYTES = 256
_MAX_SNIPPET_LEN = 80


class UpdaterError(Exception):
    """Raised on runtime failures during WAN lookup or TransIP API calls."""


def get_wan_ip(
    url: str,
    *,
    timeout: float = DEFAULT_WAN_TIMEOUT,
    err: TextIO | None = None,
) -> str:
    """Fetch the current public global IPv4 address from the configured URL."""
    err_stream = err if err is not None else sys.stderr
    if url.lower().startswith("http://"):
        print(
            f"Warning: wanCheckURL uses insecure HTTP ({url}); consider switching to HTTPS",
            file=err_stream,
            flush=True,
        )

    try:
        with requests.get(
            url,
            timeout=timeout,
            stream=True,
            allow_redirects=False,
        ) as response:
            if 300 <= response.status_code < 400:
                raise UpdaterError(f"WAN IP lookup redirected ({url}): HTTP {response.status_code}")
            response.raise_for_status()
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_content(chunk_size=MAX_WAN_RESPONSE_BYTES + 1):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_WAN_RESPONSE_BYTES:
                    raise UpdaterError(
                        f"WAN IP response from {url} exceeded {MAX_WAN_RESPONSE_BYTES} bytes"
                    )
                chunks.append(chunk)
    except requests.RequestException as exc:
        raise UpdaterError(f"WAN IP lookup failed ({url}): {exc}") from exc

    try:
        raw = b"".join(chunks).decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise UpdaterError(f"Invalid non-UTF-8 response from {url}") from exc

    try:
        ip = ipaddress.IPv4Address(raw)
    except ipaddress.AddressValueError as exc:
        snippet = " ".join(raw.split())
        if len(snippet) > _MAX_SNIPPET_LEN:
            snippet = f"{snippet[:_MAX_SNIPPET_LEN]}..."
        raise UpdaterError(f"Invalid IPv4 address from {url}: {snippet!r}") from exc

    if not ip.is_global or ip.is_multicast:
        raise UpdaterError(f"Non-public IPv4 address from {url}: {ip}")

    return str(ip)


def create_transip_client(transip_cfg: TransIPConfig) -> transip.TransIP:
    """Create an authenticated TransIP API client."""
    try:
        return transip.TransIP(
            transip_cfg.login,
            private_key=transip_cfg.private_key,
            global_key=transip_cfg.global_key,
        )
    except (TransIPError, requests.RequestException, ValueError, RuntimeError) as exc:
        raise UpdaterError(f"TransIP API error: {exc}") from exc


def update_dns(
    config: Config,
    *,
    timeout: float = DEFAULT_WAN_TIMEOUT,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    """Check WAN IP and update matching TransIP A records when their content differs.

    Returns the number of DNS records updated.
    """
    stream = out if out is not None else sys.stdout
    wan_ip = get_wan_ip(config.wan_check_url, timeout=timeout, err=err)
    print(f"WAN IP: {wan_ip}", file=stream, flush=True)

    client = create_transip_client(config.transip)
    checked_a_records = 0
    updated_count = 0

    for domain_cfg in config.domains:
        try:
            domain = client.domains.get(domain_cfg.domain)
            records = domain.dns.list()
        except (TransIPError, requests.RequestException) as exc:
            raise UpdaterError(
                f"TransIP API error for domain '{domain_cfg.domain}': {exc}"
            ) from exc

        for entry in domain_cfg.dns_entries:
            if entry.type.upper() != "A":
                print(
                    f"Skipping {domain_cfg.domain} {entry.name} ({entry.type}): "
                    "only A records are updated",
                    file=stream,
                    flush=True,
                )
                continue

            matched = [
                record
                for record in records
                if record.name == entry.name and record.type.upper() == "A"
            ]
            if not matched:
                raise UpdaterError(
                    f"No matching A record '{entry.name}' found for domain '{domain_cfg.domain}'"
                )

            for record in matched:
                checked_a_records += 1
                if record.content != wan_ip:
                    dns_entry_data = {
                        "name": record.name,
                        "expire": record.expire,
                        "type": record.type,
                        "content": wan_ip,
                    }
                    try:
                        domain.dns.update(dns_entry_data)
                    except (TransIPError, requests.RequestException) as exc:
                        raise UpdaterError(
                            f"TransIP API error updating {record.name}.{domain_cfg.domain}: {exc}"
                        ) from exc
                    updated_count += 1
                    print(
                        f"Updated {domain_cfg.domain} {record.name} {record.type}: "
                        f"{record.content} -> {wan_ip} (expire {record.expire})",
                        file=stream,
                        flush=True,
                    )
                else:
                    print(
                        f"Unchanged {domain_cfg.domain} {record.name} {record.type}: "
                        f"{record.content}",
                        file=stream,
                        flush=True,
                    )

    if checked_a_records == 0:
        raise UpdaterError("No A records were checked; configure at least one A entry")

    return updated_count
