# TransIP Dynamic DNS

[![CI](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml/badge.svg)](https://github.com/frankforpresident/transip-dynamic-dns/actions/workflows/ci.yml)

Updates TransIP DNS `A` records to match your current public IPv4 address.

Runs as a one-shot command by default (well suited for Kubernetes `CronJob` or system `cron`), with an optional `--interval` flag for loop mode.

## Features

- Updates one or more TransIP domains and `A` records in a single run
- Supports TransIP global API tokens (`globalKey: true`) so updates keep working after your public IP changes
- Validates WAN responses as public IPv4 addresses (bounded response size, redirects disabled, HTTP/socket timeouts) before touching DNS
- Fails cleanly when a configured `A` record is missing at TransIP or when no `A` records are checked
- Clean exit codes and single-line errors on stderr (full tracebacks with `--debug`)
- Non-root (`65532:65532`, works under any UID), read-only container image published to GitHub Container Registry (`linux/amd64`, `linux/arm64`)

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
| `domainsToCheck.domains[].dnsEntries[].type` | string | yes | - | Record type; only `A` records are updated, other types are skipped (at least one `A` record must be checked) |
| `wanCheckURL` | string | no | `https://icanhazip.com` | HTTPS endpoint returning the current public IPv4 address as plain text (at most 256 bytes, redirects rejected; `http://` prints a warning on stderr) |

Legacy configuration keys such as `logLocation`, `logLevel`, and `dnsCheckInterval` are accepted and ignored so existing v2 configuration files continue to load.

### Safety and timeouts

- WAN IP responses are streamed with a 256-byte cap, redirects are disabled (`allow_redirects=False`), and the response must parse as a public global non-multicast IPv4 address (private, loopback, link-local, CGNAT, multicast, reserved, and documentation ranges are rejected).
- WAN lookups use a 15-second HTTP timeout. TransIP authentication and API requests use a 30-second HTTP timeout (connect and read) enforced via a custom `requests` `HTTPAdapter` mounted on the `python-transip` session before authentication so calls cannot hang indefinitely.
- All configured domains and entries are processed in a run even if one fails. Every configured `A` entry must match an existing `A` record at TransIP, and at least one `A` record must be checked per run; if any domain or entry fails, the run updates everything else it can and then exits with code `1` reporting all errors on stderr.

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

- `0`: All configured `A` records were checked and are already up to date or were updated successfully
- `1`: Runtime error (WAN lookup failure, redirect, oversized/non-public/invalid WAN answer, TransIP API error including HTTP 401, missing configured `A` record at TransIP, or zero `A` records checked)
- `2`: Missing, non-UTF-8, or invalid configuration, missing/unreadable/non-UTF-8/empty private key file, or invalid CLI arguments

In loop mode (`--interval`), configuration and key files are loaded once at startup (restart the container after changing either file). Invalid configuration still exits immediately with `2`; runtime errors during a check are logged to stderr and the loop continues on the next interval.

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

The container defaults to UID/GID `65532` and works under any UID. If your host private key is mode `0600` owned by your user, pass `--user "$(id -u):$(id -g)"` to `docker run` (or set `user: "${UID:-1000}:${GID:-1000}"` in `docker-compose.yml`) so the container can read the key without loosening host permissions.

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
      activeDeadlineSeconds: 120
      backoffLimit: 0
      template:
        spec:
          restartPolicy: Never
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
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/python -m transip_ddns --config data/config.json
```

Run checks:

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
```

## Releases

1. Bump `__version__` in `transip_ddns/__init__.py` and add an entry to `CHANGELOG.md`.
2. Merge to `master` and push an annotated or lightweight tag `vX.Y.Z` pointing to a commit on `master`.
3. The Release workflow verifies the tag matches `__version__` and is on `master`, runs lint, tests, and image smoke checks, pushes `ghcr.io/frankforpresident/transip-dynamic-dns` with tags `vX.Y.Z`, `X.Y.Z`, and `X.Y` for `linux/amd64` and `linux/arm64`, and verifies `--version` on both platforms.
4. **First release**: in GitHub Packages, set the `transip-dynamic-dns` package visibility to **public**, then verify anonymous pulls work for both platforms:

```sh
docker pull --platform linux/amd64 ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
docker pull --platform linux/arm64 ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

Prefer cutting a new patch version (`vX.Y.(Z+1)`) over deleting or re-pushing an existing tag.

## Migrating from v2

- **Image registry**: switch from `frankforpresident/transip-dynamic-dns` on Docker Hub to `ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0`.
- **Execution mode**: v3 runs once and exits by default. To keep the v2 hourly loop behavior, pass `--interval 60`.
- **Loop mode behavior**: config and private key files are read once at startup (restart the container after changing config or key). Runtime errors are logged to stderr and the loop continues instead of stopping the container.
- **Removed `schedule`**: the `schedule` dependency has been removed; `--interval` uses a simple sleep loop.
- **Entry point**: `transip-ddns.py` was replaced by the `transip_ddns` package (`python -m transip_ddns`).
- **Config file**: v2 configs continue to work (`logLocation` and other old keys are ignored). Switch `wanCheckURL` from `http://` to `https://icanhazip.com` (`http://` prints a warning on stderr). Optionally add `"globalKey": true` under `transip` for non-whitelisted API key pairs.
- **Container user and key permissions**: the container now runs as UID/GID `65532` with no filesystem writes needed. Mount volumes read-only (`:ro`). If your host key file is mode `0600` (for example `~/.ssh/id_rsa.transip`), run the container with `--user "$(id -u):$(id -g)"` (or `user: "${UID:-1000}:${GID:-1000}"` in Compose) so the container can read it without changing file permissions.
