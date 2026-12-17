# Examples

All examples below use `example.com` / `example.org` and placeholder paths. Images are published to GitHub Container Registry with semantic version tags (`v3.0.0`, `3.0.0`, `3.0`; no `latest` tag is published).

```sh
docker pull ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

## Multiple domains and records

Update several domains and `A` records in a single run. Each domain is fetched once per check, and non-`A` entries (if listed) are skipped safely. This example enables `globalKey: true` for dynamic public IPs (see [Using `globalKey` with dynamic public IPs](configuration.md#using-globalkey-with-dynamic-public-ips) for the required TransIP key-pair setting and security trade-offs):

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

Restrict your private key permissions first (`chmod 600 secrets/private.key`), then run with `--user "$(id -u):$(id -g)"` so the container can read it without loosening host permissions. (If you prefer the default container user `65532:65532`, `chown 65532:65532` the key with mode `0400` or `0600` and omit `--user`.)

One-shot check (exits after checking once):

```sh
docker run --rm --read-only \
  --user "$(id -u):$(id -g)" \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
```

Continuous loop mode (checks every 60 minutes):

```sh
docker run -d --name transip-dynamic-dns --restart unless-stopped --read-only \
  --user "$(id -u):$(id -g)" \
  -v "$(pwd)/data/config.json:/data/config.json:ro" \
  -v "$(pwd)/secrets/private.key:/secrets/private.key:ro" \
  ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 --interval 60
```

## Docker Compose with `--interval`

A ready-to-use file is included in [docker-compose.yml](../docker-compose.yml):

```yaml
services:
  dyndns:
    image: ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0
    container_name: transip-dynamic-dns
    restart: unless-stopped
    read_only: true
    # If ./secrets/private.key is mode 0600 owned by your host user,
    # uncomment and set your literal `id -u` and `id -g` values:
    # user: "1000:1000"
    command: ["--interval", "60"]
    volumes:
      - ./data/config.json:/data/config.json:ro
      - ./secrets/private.key:/secrets/private.key:ro
```

If `./secrets/private.key` is mode `0600` owned by your host user, uncomment `user:` and set it to your `id -u`:`id -g` values (or `chown 65532:65532` the key with mode `0400`/`0600`) before starting the service:

```sh
docker compose up -d
```

In loop mode, `config.json` and `private.key` are read once at startup. Because `docker compose up -d` does not restart a running container when only bind-mounted file contents change, reload after editing either file with:

```sh
docker compose restart dyndns
```

(Or recreate with `docker compose up -d --force-recreate`.)

## Plain cron on a host

Keep `private.key` at mode `0600` owned by the cron user, and write logs to a user-writable full path (replace `<user>` with your username; cron does not reliably expand shell variables in every setup). To log under `/var/log/transip-ddns.log`, run from root's crontab or pre-create a log file owned by the cron user.

### With Docker

Run every 15 minutes from `crontab -e` (replace `1000:1000` with your `id -u`/`id -g`, or omit `--user` if the key is owned by UID `65532` with mode `0400`/`0600`):

```cron
*/15 * * * * docker run --rm --read-only --user 1000:1000 -v /home/<user>/.config/transip-ddns/config.json:/data/config.json:ro -v /home/<user>/.config/transip-ddns/private.key:/secrets/private.key:ro ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0 >> /home/<user>/transip-ddns.log 2>&1
```

### With a local Python virtualenv

Assuming this repository is checked out at `/opt/transip-ddns` with dependencies installed in `/opt/transip-ddns/.venv` (see [Running locally with Python](#running-locally-with-python)), `cd` into the checkout so `python -m transip_ddns` finds the package. In this variant, set `transip.privateKeyPath` in `config.json` to the host path (for example `/home/<user>/.config/transip-ddns/private.key`), not `/secrets/private.key`:

```cron
*/15 * * * * cd /opt/transip-ddns && TRANSIP_DDNS_CONFIG=/home/<user>/.config/transip-ddns/config.json /opt/transip-ddns/.venv/bin/python -m transip_ddns >> /home/<user>/transip-ddns.log 2>&1
```

## Kubernetes CronJob

### Using a Kubernetes Secret

Create the `ConfigMap` (this example enables `globalKey: true`; see [Using `globalKey` with dynamic public IPs](configuration.md#using-globalkey-with-dynamic-public-ips) for the required TransIP key-pair setting and trade-offs) and `Secret`:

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

Deploy the hardened `CronJob` (passes the Kubernetes Pod Security `restricted` profile; default Secret file mode `0644` is readable by UID `65532`):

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
          automountServiceAccountToken: false
          securityContext:
            runAsNonRoot: true
            runAsUser: 65532
            runAsGroup: 65532
            seccompProfile:
              type: RuntimeDefault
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

Instead of creating the `Secret` manually with `kubectl`, sync the PEM key from an external store. This manifest uses `external-secrets.io/v1` (requires an External Secrets Operator release that serves `v1`; older releases use `external-secrets.io/v1beta1`). The generated `Secret` name and key (`transip-dynamic-dns-key` / `private.key`) match the `CronJob` manifest above without changes:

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
        # For a Vault/OpenBao KV v2 ClusterSecretStore with `path: secret`,
        # `dns/transip` reads the secret stored at `secret/dns/transip`.
        key: dns/transip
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
