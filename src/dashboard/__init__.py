# Dashboard package (M10). Read-only view on loopback behind a token (FR-11).
"""Dashboard (M10). See server.py for why it is loopback only and GET only."""

from dashboard.server import (
    DEFAULT_PORT,
    LOOPBACK,
    TOKEN_HEADER,
    DashboardHandler,
    build_server,
    load_runs,
    loss_chart,
    metrics_table,
    render_page,
    serve,
    startup_banner,
)

__all__ = [
    "DEFAULT_PORT",
    "LOOPBACK",
    "TOKEN_HEADER",
    "DashboardHandler",
    "build_server",
    "load_runs",
    "loss_chart",
    "metrics_table",
    "render_page",
    "serve",
    "startup_banner",
]
