# Examples

All examples below use `example.com` / `example.org` and placeholder paths. Images are published to GitHub Container Registry with semantic version tags (`v3.0.0`, `3.0.0`, `3.0`; no `latest` tag is published).

```sh
docker pull ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

## Multiple domains and records

Update several domains and `A` records in a single run. Each domain is fetched once per check, and non-`A` entries (if listed) are skipped safely.

```json
{
  "transip": {
    "login": "example-user",
    "privateKeyPath": "/secrets/private.key",
    "globalKey": true
  },
  "domainsToCheck": {
    "domains": [
      {
        "domain": "example.com",
        "dnsEntries": [
          { "name": "@", "type": "A" },
          { "name": "home", "type": "A" },
          { "name": "vpn", "type": "A" }
        ]
      },
      {
        "domain": "example.org",
        "dnsEntries": [
          { "name": "@", "type": "A" },
          { "name": "mail", "type": "A" }
        ]
      }
    ]
  },
  "wanCheckURL": "https://icanhazip.com"
}
```

## Docker one-shot and loop mode

One-shot check (exits after checking once):

```sh
docker run --rm --read-only \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

Continuous loop mode (checks every 60 minutes):

```sh
docker run -d --name transip-dynamic-dns --restart unless-stopped --read-only \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 --interval 60
```

The container defaults to UID/GID `65532` and works under any UID. If your host private key is mode `0600` owned by your user, pass `--user "$(id -u):$(id -g)"` so the container can read it without changing host file permissions.

## Docker Compose with `--interval`

A ready-to-use file is included in [docker-compose.yml](../docker-compose.yml):

```yaml
services:
  dyndns:
    image: ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
    container_name: transip-dynamic-dns
    restart: unless-stopped
    read_only: true
    # Uncomment if ./secrets/private.key is mode 0600 owned by your host user:
    # user: "${UID:-1000}:${GID:-1000}"
    command: ["--interval", "60"]
    volumes:
      - ./data/config.json:/data/config.json:ro
      - ./secrets/private.key:/secrets/private.key:ro
```

Start or restart after editing `config.json` or `private.key` (both are loaded once at startup in loop mode):

```sh
docker compose up -d
```

## Plain cron on a host

### With Docker

Run every 15 minutes from a user's `crontab -e`:

```cron
*/15 * * * * docker run --rm --read-only --user 1000:1000 -v /etc/transip-ddns/config.json:/data/config.json:ro -v /etc/transip-ddns/private.key:/secrets/private.key:ro ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 >> /var/log/transip-ddns.log 2>&1
```

Replace `1000:1000` with the UID/GID that owns `/etc/transip-ddns/private.key` (or omit `--user` if readable by UID `65532`).

### With a local Python virtualenv

```cron
*/15 * * * * TRANSIP_DDNS_CONFIG=/etc/transip-ddns/config.json /opt/transip-ddns/.venv/bin/python -m transip_ddns >> /var/log/transip-ddns.log 2>&1
```

## Kubernetes CronJob

### Using a Kubernetes Secret

Create the `ConfigMap` and `Secret`:

```yaml
apiVersion: v1
kind: ConfigMap
metadata:
  name: transip-dynamic-dns-config
data:
  config.json: |
    {
      "transip": {
        "login": "example-user",
        "privateKeyPath": "/secrets/private.key",
        "globalKey": true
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

```sh
kubectl create secret generic transip-dynamic-dns-key \
  --from-file=private.key=secrets/private.key
```

Deploy the hardened `CronJob` (default Secret file mode `0644` is readable by UID `65532`):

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

### Variant with External Secrets Operator (`ExternalSecret`)

Instead of creating the `Secret` manually with `kubectl`, sync the PEM key from an external store (for example a `ClusterSecretStore` named `vault` at path `secret/dns/transip` with property `private_key`). The generated `Secret` name and key (`transip-dynamic-dns-key` / `private.key`) match the `CronJob` manifest above without changes:

```yaml
apiVersion: external-secrets.io/v1
kind: ExternalSecret
metadata:
  name: transip-dynamic-dns-key
spec:
  refreshInterval: 1h
  secretStoreRef:
    kind: ClusterSecretStore
    name: vault
  target:
    name: transip-dynamic-dns-key
    creationPolicy: Owner
  data:
    - secretKey: private.key
      remoteRef:
        key: secret/dns/transip
        property: private_key
```

## Running locally with Python

Requires Python 3.11 or newer. Install dependencies with hash verification:

```sh
python -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.txt
.venv/bin/python -m transip_ddns --config data/config.json
```

For development (lint, format check, and unit tests):

```sh
.venv/bin/pip install --require-hashes -r requirements-dev.txt
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
```
