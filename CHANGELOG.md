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
- Container now runs as non-root UID/GID `65532` and requires no writable root filesystem.
- Default config path is `/data/config.json` (override with `--config` or `TRANSIP_DDNS_CONFIG`).

### Added

- Optional `transip.globalKey` boolean configuration option (default `false`) to request any-IP TransIP API tokens (`global_key=True`).
- CLI flags: `--config`, `--interval`, `--debug`, `--version`, `--help`.
- Structured exit codes (`0` success, `1` runtime error, `2` configuration error) with single-line stderr errors (tracebacks with `--debug`).
- Strict IPv4 validation of WAN lookup responses and HTTP timeouts before making DNS updates.
- Unit test suite with `pytest`, linting and formatting with `ruff`, GitHub Actions CI and GHCR release workflows, and Dependabot configuration.

### Fixed

- Fetched each TransIP domain once per check instead of twice.
- Restricted DNS updates to `A` records only, skipping non-`A` entries safely.
- Handled TransIP API errors (including HTTP 401) cleanly instead of crashing with unhandled tracebacks.

### Removed

- Legacy Travis CI badge and references.
- Legacy `transip-ddns.py` script.
