# Dashboard CLI (M10): start the read-only view on loopback.
"""Start the dashboard.

    python run_dashboard.py --port 8765

Prints the URL with the token it generated. The token is new on every start,
so a URL from a previous session will not open the page.
"""

from __future__ import annotations

import argparse
import sys

from dashboard.server import DEFAULT_PORT, RESULTS_DIR, serve


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and serve until interrupted."""
    parser = argparse.ArgumentParser(
        prog="run_dashboard.py",
        description="Read-only view of saved measurement runs (FR-11).",
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help="loopback port to bind; 0 picks a free one",
    )
    parser.add_argument(
        "--results", default=RESULTS_DIR,
        help="directory holding saved runs",
    )
    args = parser.parse_args(argv)
    serve(args.port, args.results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
