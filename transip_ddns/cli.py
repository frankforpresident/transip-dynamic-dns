"""Command-line interface for transip-ddns."""

import argparse
from collections.abc import Sequence
import math
import os
import socket
import sys
import time
import traceback
from typing import TextIO

from transip_ddns import __version__
from transip_ddns.config import (
    CONFIG_ENV_VAR,
    DEFAULT_CONFIG_PATH,
    ConfigError,
    load_config,
)
from transip_ddns.updater import UpdaterError, update_dns

EXIT_OK = 0
EXIT_RUNTIME_ERROR = 1
EXIT_CONFIG_ERROR = 2
DEFAULT_SOCKET_TIMEOUT = 30.0


def _positive_minutes(value: str) -> float:
    try:
        minutes = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid interval value: {value!r}") from exc
    if not math.isfinite(minutes) or minutes <= 0:
        raise argparse.ArgumentTypeError("interval must be a positive number of minutes")
    return minutes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="transip-ddns",
        description="Update TransIP DNS A records with the current WAN IPv4 address.",
    )
    parser.add_argument(
        "--config",
        default=None,
        metavar="PATH",
        help=f"Path to config JSON file (default: ${CONFIG_ENV_VAR} or {DEFAULT_CONFIG_PATH})",
    )
    parser.add_argument(
        "--interval",
        type=_positive_minutes,
        default=None,
        metavar="MINUTES",
        help="Run continuously every MINUTES minutes instead of exiting after one check",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print full tracebacks on error",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def resolve_config_path(flag_value: str | None) -> str:
    if flag_value:
        return flag_value
    env_value = os.environ.get(CONFIG_ENV_VAR, "").strip()
    if env_value:
        return env_value
    return DEFAULT_CONFIG_PATH


def _report_error(exc: BaseException, *, debug: bool, err: TextIO) -> None:
    if debug:
        traceback.print_exception(type(exc), exc, exc.__traceback__, file=err)
        err.flush()
        return
    single_line = " ".join(str(exc).split())
    print(f"Error: {single_line}", file=err, flush=True)


def main(
    argv: Sequence[str] | None = None,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    stdout = out if out is not None else sys.stdout
    stderr = err if err is not None else sys.stderr

    parser = build_parser()
    args = parser.parse_args(argv)
    config_path = resolve_config_path(args.config)

    try:
        config = load_config(config_path)
    except ConfigError as exc:
        _report_error(exc, debug=args.debug, err=stderr)
        return EXIT_CONFIG_ERROR

    previous_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(DEFAULT_SOCKET_TIMEOUT)
    try:
        if args.interval is None:
            try:
                update_dns(config, out=stdout, err=stderr)
            except (UpdaterError, Exception) as exc:
                _report_error(exc, debug=args.debug, err=stderr)
                return EXIT_RUNTIME_ERROR
            return EXIT_OK

        sleep_seconds = args.interval * 60.0
        try:
            while True:
                try:
                    update_dns(config, out=stdout, err=stderr)
                except (UpdaterError, Exception) as exc:
                    _report_error(exc, debug=args.debug, err=stderr)
                time.sleep(sleep_seconds)
        except KeyboardInterrupt:
            return EXIT_OK
    finally:
        socket.setdefaulttimeout(previous_timeout)
