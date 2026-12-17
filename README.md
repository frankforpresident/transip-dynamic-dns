# TransIP Dynamic DNS

[![CI](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml/badge.svg)](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/frankforpresident/transip-dynamic-dns)](https://github.com/frankforpresident/transip-dynamic-dns/releases/latest)
[![GHCR](https://img.shields.io/badge/GHCR-transip--dynamic--dns-blue?logo=docker&logoColor=white)](https://github.com/frankforpresident/transip-dynamic-dns/pkgs/container/transip-dynamic-dns)

Keep your TransIP DNS `A` records in sync with your current public IPv4 address.

## How it works

```mermaid
flowchart LR
    A["WAN lookup (HTTPS)"] --> B["Validate public IPv4"]
    B --> C["TransIP API (fetch records)"]
    C --> D{"IP changed?"}
    D -->|Yes| E["Update A record"]
    D -->|No| F["Unchanged"]
```

- **One-shot by default**: checks once and exits cleanly for Kubernetes `CronJob` or host `cron`, with an optional `--interval MINUTES` flag for loop mode.
- **Safe WAN validation**: streams at most 256 bytes with redirects disabled and requires a public global non-multicast IPv4 address before calling TransIP.
- **Dynamic-IP friendly**: supports TransIP global API tokens (`globalKey: true`) so authentication keeps working after your public IP changes.
- **Hardened container**: runs as non-root (`65532:65532`, works under any UID) on a read-only root filesystem, published for `linux/amd64` and `linux/arm64`.

## Quick start

1. Create `data/config.json` (starting from [data/config-example.json](data/config-example.json)), place your TransIP PEM private key at `secrets/private.key` (see [secrets/private.key.example](secrets/private.key.example)), and restrict its permissions with `chmod 600 secrets/private.key`:

```json
{
  "transip": {
    "login": "example-user",
    "privateKeyPath": "/secrets/private.key",
    "globalKey": false
  },
  "domainsToCheck": {
    "domains": [
      {
        "domain": "example.com",
        "dnsEntries": [
          { "name": "@", "type": "A" },
          { "name": "home", "type": "A" }
        ]
      }
    ]
  }
}
```

> For dynamic public IPs, set `"globalKey": true` using a dedicated TransIP API key pair with **"accept only whitelisted IP addresses"** turned **off**. Because TransIP API keys act on the whole account and an unwhitelisted key works from any IP if leaked, keep the key file protected and avoid relaxing a shared key. See [Using `globalKey` with dynamic public IPs](docs/configuration.md#using-globalkey-with-dynamic-public-ips).

2. Run a one-shot check with Docker:

```sh
docker run --rm --read-only \
  --user "$(id -u):$(id -g)" \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

Passing `--user "$(id -u):$(id -g)"` lets the container read a mode `0600` key without loosening permissions. You can omit `--user` if the key is owned by UID `65532` (mode `0400` or `0600`); see [Permission denied on the private key file](docs/troubleshooting.md#permission-denied-on-the-private-key-file).

## CLI options

Pass flags after the image name (or to `python -m transip_ddns`):

| Flag | Description |
| --- | --- |
| `--config PATH` | Config JSON path (default: `$TRANSIP_DDNS_CONFIG` or `/data/config.json`) |
| `--interval MINUTES` | Run continuously every `MINUTES` minutes instead of exiting after one check |
| `--debug` | Print full tracebacks on error instead of single-line stderr messages |
| `--version` | Show version and exit |

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | All configured `A` records checked and already up to date or updated |
| `1` | Runtime error (WAN lookup or validation failure, TransIP API error, missing `A` record, or zero `A` records checked) |
| `2` | Missing, non-UTF-8, or invalid config or private key file, or invalid CLI arguments |

In `--interval` loop mode, invalid configuration still exits immediately with `2`; runtime errors are logged to stderr and the loop continues on the next interval.

## Documentation

| Guide | Contents |
| --- | --- |
| [Configuration](docs/configuration.md) | Full config schema and defaults, `globalKey` setup, WAN validation rules, timeouts, config precedence |
| [Examples](docs/examples.md) | Multiple domains, Docker Compose, host `cron`, Kubernetes `CronJob` (Secret and External Secrets), running locally |
| [Troubleshooting](docs/troubleshooting.md) | HTTP 401 errors, key permissions, missing `A` records, WAN failures, timeouts, exit codes, `--debug` |
| [Migrating from v2](docs/migration-v2.md) | Upgrading from v2 Docker Hub images, loop mode, and legacy configs |
| [Changelog](CHANGELOG.md) | Release history |

## Releases

To cut a release, bump `__version__` in [transip_ddns/__init__.py](transip_ddns/__init__.py), update pinned image tags (`README.md`, `docs/`, `docker-compose.yml`) and [CHANGELOG.md](CHANGELOG.md), merge to `master`, and push tag `vX.Y.Z`. The [Release workflow](.github/workflows/release.yml) verifies tag ancestry and version parity, runs checks, and publishes `vX.Y.Z`, `X.Y.Z`, and `X.Y` tags (`linux/amd64`, `linux/arm64`) to GHCR. Prefer cutting a new patch tag over re-pushing an existing tag.
