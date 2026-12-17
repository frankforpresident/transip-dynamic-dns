# Migrating from v2 to v3

Version 3 is a clean rewrite designed for one-shot scheduling (`CronJob`, `cron`) and hardened containers, while keeping existing v2 `config.json` files working.

## Key changes

- **Image registry**: switch from `frankforpresident/transip-dynamic-dns` on Docker Hub to `ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0` (`linux/amd64` and `linux/arm64`). No `latest` tag is published; pin a version tag such as `v3.0.0` or `3.0`.
- **Default execution mode**: v3 runs once and exits by default. To keep the v2 hourly loop behavior, pass `--interval 60` (see [Examples](examples.md#docker-one-shot-and-loop-mode)).
- **Loop mode behavior**: config and private key files are read once at startup (restart the container after changing either file). Runtime errors are logged to stderr and the loop continues on the next interval instead of stopping the container.
- **Removed `schedule`**: the `schedule` dependency was removed; `--interval` uses a simple sleep loop.
- **Entry point**: the single `transip-ddns.py` script was replaced by the `transip_ddns` Python package (`python -m transip_ddns`).
- **Default config path**: `/data/config.json` (override with `--config PATH` or `TRANSIP_DDNS_CONFIG`).
- **Config file compatibility**: v2 configs continue to load (`logLocation`, `logLevel`, `dnsCheckInterval`, and entry `expire` are accepted and ignored). Update `wanCheckURL` from `http://` to `https://icanhazip.com` (`http://` prints a warning on stderr). Optionally add `"globalKey": true` under `transip` for non-whitelisted API key pairs (see [Configuration](configuration.md#using-globalkey-with-dynamic-public-ips)).
- **Container user and key permissions**: the container now runs as non-root UID/GID `65532` with no filesystem writes required. Mount config and key volumes read-only (`:ro`). Keep your host key file at mode `0600` (for example `~/.ssh/id_rsa.transip`) and run the container with `--user "$(id -u):$(id -g)"` (or set your literal `id -u`/`id -g` in Compose `user: "1000:1000"`) so the container can read it without loosening permissions (see [Troubleshooting](troubleshooting.md#permission-denied-on-the-private-key-file)).
- **Strict record checks**: runs now fail with exit code `1` if a configured `A` entry has no matching `A` record at TransIP or if zero `A` records were checked (other domains and entries in the same run are still updated first).
