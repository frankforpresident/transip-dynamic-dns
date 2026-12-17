# transip-dynamic-dns

Dynamic DNS updater that checks the current public IPv4 address and updates matching TransIP DNS `A` records. Runs one-shot by default (for cron or Kubernetes CronJob) or on a loop with `--interval`.

## Layout

- `transip_ddns/`: Python package (`__init__.py` holds `__version__`, `__main__.py`, `cli.py`, `config.py`, `updater.py`).
- `tests/`: pytest suite with all network and TransIP calls mocked.
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`: multi-stage slim image running as UID/GID 65532 with a read-only root filesystem.
- `.github/workflows/ci.yml`: lint, test, and Docker build on PRs and pushes to `master`.
- `.github/workflows/release.yml`: verify, then build and push multi-arch images to GHCR on `v*.*.*` tags.
- `data/config-example.json`, `secrets/private.key.example`: harmless placeholder examples only.

## Setup and verification

```sh
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
```

Run before finishing any change:

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
docker build -t transip-ddns:test .
actionlint
```

## Conventions

- Python 3.11+ with type annotations; lint and format with `ruff` (configured in `pyproject.toml`).
- Validate WAN responses as strict IPv4 (`ipaddress.IPv4Address`) before any DNS call, and set HTTP timeouts on WAN requests.
- Update only `A` records whose content differs, preserving `name`, `type`, and `expire`. Fetch each domain once per run.
- Print normal progress to stdout (unbuffered) and errors as a single line on stderr (tracebacks only with `--debug`).
- Preserve exit codes: `0` ok, `1` runtime/API/WAN error, `2` missing or invalid config/CLI usage.
- Keep the container working with `--read-only` and `--user 65532:65532`: never write to disk at runtime.
- Pin exact versions in `requirements.txt` and `requirements-dev.txt` (prefer versions published at least 7 days ago).
- Pin every third-party GitHub Action to a full commit SHA with a version comment, and pin base image tags with digests.

## Releases

1. Bump `__version__` in `transip_ddns/__init__.py`.
2. Add the release entry to `CHANGELOG.md`.
3. After merging to `master`, the repository owner creates and pushes tag `vX.Y.Z`.
4. `.github/workflows/release.yml` runs checks and publishes `ghcr.io/frankforpresident/transip-dynamic-dns` with tags `vX.Y.Z`, `X.Y.Z`, and `X.Y` for `linux/amd64` and `linux/arm64`.

Agents never push, create tags, or publish images or releases.

## Public repository rules

This repository is public:

- Never commit real API keys, tokens, credentials, real domains, IP addresses, or private infrastructure details.
- Use `example.com` and obvious placeholders in docs, tests, and example files.
- Never call the real TransIP API during tests or local verification.

## What not to do

- Do not push branches or tags, open releases, or publish container images.
- Do not bypass IPv4 validation, drop HTTP timeouts, or catch-and-ignore runtime errors in one-shot mode.
- Do not require root privileges or writable container filesystems.
- Do not add a license file without the owner's explicit decision.
