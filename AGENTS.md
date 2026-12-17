# transip-dynamic-dns

Dynamic DNS updater that checks the current public IPv4 address and updates matching TransIP DNS `A` records. Runs one-shot by default (for cron or Kubernetes CronJob) or on a loop with `--interval`.

## Layout

- `transip_ddns/`: Python package (`__init__.py` holds `__version__`, `__main__.py`, `cli.py`, `config.py`, `updater.py`).
- `tests/`: pytest suite with all network and TransIP calls mocked.
- `docs/`: reference documentation (`configuration.md`, `examples.md`, `troubleshooting.md`, `migration-v2.md`).
- `requirements.in`, `requirements-dev.in`: direct dependency sources; `requirements.txt`, `requirements-dev.txt`: full hashed lockfiles compiled with `pip-tools`.
- `Dockerfile`, `.dockerignore`, `docker-compose.yml`: multi-stage slim image running as UID/GID 65532 (works under any UID) with a read-only root filesystem.
- `.github/workflows/ci.yml`: lint, test, multi-arch Docker build (`linux/amd64,linux/arm64`), and read-only `--version` smoke check on PRs and pushes to `master`.
- `.github/workflows/release.yml`: verify tag (`vX.Y.Z` matches `__version__` and is an ancestor of `origin/master`), lint, test, build/smoke, push multi-arch images to GHCR, and run `--version` on both pushed platforms.
- `data/config-example.json`, `secrets/private.key.example`: harmless placeholder examples only.

## Setup and verification

```sh
python -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.txt
```

Run before finishing any change:

```sh
.venv/bin/ruff check .
.venv/bin/ruff format --check .
.venv/bin/pytest
docker build -t transip-ddns:test .
actionlint
```

Re-lock dependencies with Python 3.13 (matching CI and the container image) after editing `requirements.in` or `requirements-dev.in` (using a 7-day cooldown):

```sh
python3.13 -m venv .venv-lock
.venv-lock/bin/pip install pip-tools==7.7.0
.venv-lock/bin/pip-compile --generate-hashes --strip-extras --no-emit-index-url --pip-args='--uploaded-prior-to=P7D' requirements.in
.venv-lock/bin/pip-compile --generate-hashes --strip-extras --no-emit-index-url --pip-args='--uploaded-prior-to=P7D' requirements-dev.in
```

## Conventions

- Python 3.11+ with type annotations; lint and format with `ruff` (configured in `pyproject.toml`).
- WAN lookup safety: stream response with a 256-byte cap, disable redirects (`allow_redirects=False`), warn on stderr for `http://`, and require a public global non-multicast IPv4 (`ipaddress.IPv4Address`, `is_global` and not `is_multicast`) before any DNS call.
- Timeouts: 15s HTTP timeout on WAN requests and a 30s HTTP timeout enforced on every TransIP auth and API request via a `requests.adapters.HTTPAdapter` subclass mounted on the client session before auth (`_TimedTransIP`).
- Update only `A` records whose content differs, preserving `name`, `type`, and `expire`. Fetch each domain once per run. Process all configured domains and entries before failing (exit 1) if any domain/entry errored, any configured `A` entry had no matching record at TransIP, or zero `A` records were checked.
- Print normal progress to stdout (unbuffered) and errors as a single line on stderr (tracebacks only with `--debug`).
- Preserve exit codes: `0` ok, `1` runtime/API/WAN/missing-record error, `2` missing, non-UTF-8, or invalid config/key/CLI usage.
- Keep the container working with `--read-only` and `--user 65532:65532` (or any arbitrary UID): never write to disk at runtime.
- Lock full runtime and dev closures with SHA-256 hashes (versions published at least 7 days ago) and install with `--require-hashes`.
- Pin every third-party GitHub Action by full commit SHA with a version comment, and pin `# syntax=` and base image tags by multi-arch index digest.
- Update `docs/` (and `README.md` if affected) whenever a CLI flag, config key, default, exit code, or error string changes.

## Releases

1. Bump `__version__` in `transip_ddns/__init__.py`, bump the pinned image tag (`ghcr.io/frankforpresident/transip-dynamic-dns:vX.Y.Z`) in `README.md`, `docs/`, and `docker-compose.yml`, and add the entry to `CHANGELOG.md`.
2. Merge to `master`. The repository owner creates and pushes tag `vX.Y.Z` on `master`.
3. `.github/workflows/release.yml` verifies tag ancestry and version parity, runs checks, publishes `ghcr.io/frankforpresident/transip-dynamic-dns` with tags `vX.Y.Z`, `X.Y.Z`, and `X.Y` for `linux/amd64` and `linux/arm64`, and verifies `--version` on both platforms.
4. **First release only**: in GitHub Packages, change the `transip-dynamic-dns` package visibility to public, then verify anonymous pulls for both platforms:
   `docker pull --platform linux/amd64 ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0` and `docker pull --platform linux/arm64 ghcr.io/frankforpresident/transip-dynamic-dns:v3.0.0`.
5. Prefer cutting a new patch release (`vX.Y.(Z+1)`) over deleting or force-pushing an existing tag.

Agents never push, create tags, or publish images or releases.

## Public repository rules

This repository is public:

- Never commit real API keys, tokens, credentials, real domains, IP addresses, or private infrastructure details.
- Use `example.com` and obvious placeholders in docs, tests, and example files.
- Never call the real TransIP API during tests or local verification.

## What not to do

- Do not push branches or tags, open releases, or publish container images.
- Do not bypass IPv4/public-IP validation, drop HTTP/socket timeouts, or treat missing configured `A` records as success.
- Do not require root privileges or writable container filesystems.
- Do not add a license file without the owner's explicit decision.
