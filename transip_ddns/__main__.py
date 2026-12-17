"""Module entry point for `python -m transip_ddns`."""

import sys

from transip_ddns.cli import main

if __name__ == "__main__":
    sys.exit(main())
