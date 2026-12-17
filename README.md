# TransIP Dynamic DNS

[![CI](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml/badge.svg)](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml)

Updates TransIP DNS `A` records to match your current public IPv4 address.

Runs as a one-shot command by default (well suited for Kubernetes `CronJob` or system `cron`), with an optional `--interval` flag for loop mode.

## Features

- Updates one or more TransIP domains and `A` records in a single run
- Supports TransIP global API tokens (`globalKey: true`) so updates keep working after your public IP changes
- Validates WAN responses as IPv4 before touching DNS, with HTTP timeouts
- Clean exit codes and single-line errors on stderr (full tracebacks with `--debug`)
- Non-root (`65532:65532`), read-only container image published to GitHub Container Registry (`linux/amd64`, `linux/arm64`)

## Configuration

Copy `data/config-example.json` to `data/config.json` and fill in your TransIP details:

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
          {
            "name": "@",
            "type": "A"
          },
          {
            "name": "home",
            "type": "A"
          }
        ]
      }
    ]
  },
  "wanCheckURL": "https://icanhazip.com"
}
```

### Configuration reference

| Field | Type | Required | Default | Description |
| --- | --- | --- | --- | --- |
| `transip.login` | string | yes | - | TransIP account username |
| `transip.privateKeyPath` | string | yes | - | Path to the PEM-encoded TransIP API RSA private key |
| `transip.globalKey` | boolean | no | `false` | Request an access token usable from any IP address (`global_key=True`) |
| `domainsToCheck.domains` | array | yes | - | List of domains to check (at least one) |
| `domainsToCheck.domains[].domain` | string | yes | - | Domain name (for example `example.com`) |
| `domainsToCheck.domains[].dnsEntries` | array | yes | - | List of DNS entries to check (at least one) |
| `domainsToCheck.domains[].dnsEntries[].name` | string | yes | - | Record name (for example `@`, `home`) |
| `domainsToCheck.domains[].dnsEntries[].type` | string | yes | - | Record type; only `A` records are updated, other types are skipped |
| `wanCheckURL` | string | no | `https://icanhazip.com` | HTTP(S) endpoint returning the current public IPv4 address as plain text |

Legacy configuration keys such as `logLocation`, `logLevel`, and `dnsCheckInterval` are accepted and ignored so existing v2 configuration files continue to load.

### Using `globalKey` with dynamic public IPs

By default, TransIP API key pairs only allow requests from whitelisted IP addresses. When your WAN IP changes, authentication fails with `401: Remote IP is not authorized for this request`.

To allow updates from any IP address:

1. In the TransIP control panel (API settings), create a key pair with **"accept only whitelisted IP addresses"** turned **off** (or disable that option on the key pair).
2. Set `"globalKey": true` under `transip` in your `config.json`.

### Config file path precedence

The configuration file path is resolved in this order:

1. `--config PATH` CLI flag
2. `TRANSIP_DDNS_CONFIG` environment variable
3. `/data/config.json` (default)

## CLI options

```text
usage: transip-ddns [-h] [--config PATH] [--interval MINUTES] [--debug] [--version]

options:
  -h, --help          show this help message and exit
  --config PATH       Path to config JSON file (default: $TRANSIP_DDNS_CONFIG or /data/config.json)
  --interval MINUTES  Run continuously every MINUTES minutes instead of exiting after one check
  --debug             Print full tracebacks on error
  --version           show program's version number and exit
```

## Exit codes

In one-shot mode (the default):

- `0`: DNS records are already up to date or were updated successfully
- `1`: Runtime error (WAN lookup failure, invalid IPv4 response, or TransIP API error including HTTP 401)
- `2`: Missing or invalid configuration, unreadable private key file, or invalid CLI arguments

In loop mode (`--interval`), invalid configuration still exits immediately with `2`; runtime errors during a check are logged to stderr and the loop continues on the next interval.

## Docker

Images are published to GitHub Container Registry:

```sh
docker pull ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

### One-shot run

```sh
docker run --rm --read-only \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

### Loop mode

```sh
docker run -d --name transip-dynamic-dns --restart unless-stopped --read-only \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 --interval 60
```

Make sure the mounted config and private key files are readable by UID/GID `65532`.

### Docker Compose

See `docker-compose.yml` for a ready-to-use Compose example running with `--interval 60` and a read-only root filesystem.

## Kubernetes CronJob example

```yaml
apiVersion: batch/v1
kind: CronJob
metadata:
  name: transip-dynamic-dns
spec:
  schedule: "*/15 * * * *"
  concurrencyPolicy: Forbid
  successfulJobsHistoryLimit: 3
  failedJobsHistoryLimit: 3
  jobTemplate:
    spec:
      template:
        spec:
          restartPolicy: OnFailure
          securityContext:
            runAsNonRoot: true
            runAsUser: 65532
            runAsGroup: 65532
          containers:
            - name: transip-dynamic-dns
              image: ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
              securityContext:
                allowPrivilegeEscalation: false
                readOnlyRootFilesystem: true
                capabilities:
                  drop:
                    - ALL
              volumeMounts:
                - name: config
                  mountPath: /data/config.json
                  subPath: config.json
                  readOnly: true
                - name: secret
                  mountPath: /secrets
                  readOnly: true
          volumes:
            - name: config
              configMap:
                name: transip-dynamic-dns-config
            - name: secret
              secret:
                secretName: transip-dynamic-dns-key
```

Store `config.json` (with `"privateKeyPath": "/secrets/private.key"` and `"domain": "example.com"`) in the `ConfigMap` and the PEM key in the `Secret` (default Secret file mode `0644` is readable by UID `65532`).

## Running locally

```sh
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m transip_ddns --config data/config.json
```

Run checks:

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
```

## Migrating from v2

- **Image registry**: switch from `frankforpresident/transip-dynamic-dns` on Docker Hub to `ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0`.
- **Execution mode**: v3 runs once and exits by default. To keep the v2 hourly loop behavior, pass `--interval 60`.
- **Removed `schedule`**: the `schedule` dependency has been removed; `--interval` uses a simple sleep loop.
- **Entry point**: `transip-ddns.py` was replaced by the `transip_ddns` package (`python -m transip_ddns`).
- **Config file**: v2 configs continue to work (`logLocation` and other old keys are ignored). Optionally add `"globalKey": true` under `transip` for non-whitelisted API key pairs.
- **Container security**: the container now runs as UID/GID `65532` and writes nothing to disk, so mount volumes read-only (`:ro`) and ensure the key file is readable by UID `65532`.
