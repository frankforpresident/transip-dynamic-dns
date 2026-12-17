# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [3.0.0] - 2026-12-17

### Breaking changes

- Replaced the single `transip-ddns.py` script with the `transip_ddns` Python package (`python -m transip_ddns`).
- Changed the default execution mode to one-shot (check once and exit); use `--interval <minutes>` for continuous loop mode.
- Dropped the `schedule` dependency.
- Moved container image publishing from Docker Hub to GitHub Container Registry (`ghcr.io/frankforpresident/transip-dynamic-dns`).
- Container now runs as non-root UID/GID `65532` (and works under any UID) and requires no writable root filesystem.
- Default config path is `/data/config.json` (override with `--config` or `TRANSIP_DDNS_CONFIG`).
- Runs now fail with exit code `1` if a configured `A` entry has no matching record at TransIP or if zero `A` records were checked.

### Added

- Optional `transip.globalKey` boolean configuration option (default `false`) to request any-IP TransIP API tokens (`global_key=True`).
- CLI flags: `--config`, `--interval`, `--debug`, `--version`, `--help`.
- Structured exit codes (`0` success, `1` runtime error, `2` configuration error) with single-line stderr errors (tracebacks with `--debug`).
- Strict public IPv4 validation (`is_global` and non-multicast), 256-byte streaming response cap, disabled redirects, `http://` warning, 15s WAN HTTP timeout, and 30s HTTP timeout enforced on every TransIP auth and API request via a session `HTTPAdapter`.
- Partial-failure resilience: all configured domains and entries are processed before failing with exit code `1` when one domain or entry errors.
- Full SHA-256 hashed dependency locking (`requirements.in`/`requirements.txt`, `requirements-dev.in`/`requirements-dev.txt`), unit tests with `pytest`, linting/formatting with `ruff`, GitHub Actions CI and multi-arch GHCR release workflows, and Dependabot configuration with 7-day cooldown.

### Fixed

- Fetched each TransIP domain once per check instead of twice.
- Restricted DNS updates to `A` records only, skipping non-`A` entries safely.
- Handled TransIP API errors (including HTTP 401) and non-UTF-8 config/key files cleanly instead of crashing with unhandled tracebacks.

### Removed

- Legacy Travis CI badge and references.
- Legacy `transip-ddns.py` script.
