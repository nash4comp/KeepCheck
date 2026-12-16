# Dashboard (M10): a read-only view of saved runs, on loopback behind a token.
"""Dashboard (M10).

Implements FR-11. Shows the metrics and the cost of saved runs on one page.

Read-only, and structurally so. The handler implements GET and nothing else;
POST, PUT, and DELETE are answered 405 because the methods are not defined
rather than because a check rejects them. There is no code path here that
writes to the store, the fixtures, or the results, so a reader does not have
to trust a guard to believe the view cannot change the measurement.

Bound to 127.0.0.1 and nothing else. The page shows caller records -- names,
addresses, allergies -- taken from transcripts, and a measurement tool has no
reason to put those on a network interface. A token generated at startup is
required on every request, so another process on the same machine cannot read
the page by guessing the port.

The chart is inline SVG with no dependency. One figure matters more than the
rest: critical information loss by orthography stratum. An aggregate loss
figure averages away the thing the project set out to find, which is whether
callers whose speech transcribes least cleanly are the ones consolidation
costs most. Two bars beside each other answer that; one bar cannot.
"""

from __future__ import annotations

import hmac
import json
import secrets
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LOOPBACK = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_HEADER = "X-Dashboard-Token"
RESULTS_DIR = "results"

STRATA_ORDER = ("conventional_transcription", "unconventional_transcription")


def load_runs(results_dir: Path | str = RESULTS_DIR) -> list[dict]:
    """Read every saved run, newest first.

    A file that will not parse is skipped rather than fatal. The dashboard is
    a view; a half-written record should not stop the rest from being read.
    """
    directory = Path(results_dir)
    if not directory.exists():
        return []

    # Both the ad-hoc runs and the baselines, because the figures a report
    # cites live in baselines/ and would otherwise be the one set of runs the
    # view could not show.
    found = list(directory.glob("*.json")) + list(
        directory.glob("baselines/*.json")
    )
    runs = []
    for path in sorted(
        found, key=lambda p: p.stat().st_mtime, reverse=True
    ):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        document["source_file"] = (
            f"baselines/{path.name}" if path.parent.name == "baselines"
            else path.name
        )
        runs.append(document)
    return runs


def _rate(value) -> str:
    """A rate, or a mark that the run did not produce one."""
    return "-" if value is None else f"{value:.2f}"


def _scores_of(run: dict) -> dict:
    """The first fixture's scores, or an empty mapping for a stopped run."""
    scores = run.get("scores") or {}
    for fixture_scores in scores.values():
        if fixture_scores:
            return fixture_scores
    return {}


def metrics_table(runs: list[dict]) -> str:
    """One row per saved run: what it measured and what it cost."""
    if not runs:
        return "<p>No saved runs. Run with --save to record one.</p>"

    rows = []
    for run in runs:
        scores = _scores_of(run)
        verdicts = _verdicts_of(run)
        cost = run.get("cost") or {}
        stopped = run.get("stopped_by")
        rows.append(
            "<tr>"
            f"<td>{_escape(run['source_file'])}</td>"
            f"<td>{_escape(run.get('prune_threshold', '-'))}</td>"
            f"<td>{run.get('exit_code', '-')}</td>"
            f"<td>{_escape(stopped) if stopped else 'completed'}</td>"
            f"<td>{_rate(scores.get('contradiction_resolution_accuracy'))}"
            "</td>"
            f"<td>{_rate(scores.get('duplicate_reduction'))}</td>"
            f"<td>{_rate(scores.get('noise_pruning'))}</td>"
            f"<td>{_rate(scores.get('critical_information_loss'))}</td>"
            f"<td>{verdicts.get('improved', '-')}</td>"
            f"<td>{verdicts.get('degraded', '-')}</td>"
            f"<td>{verdicts.get('deferred', '-')}</td>"
            f"<td>{_money(cost.get('total_cost'))}</td>"
            f"<td>{cost.get('break_even_sessions') or '-'}</td>"
            "</tr>"
        )

    header = (
        "<tr><th>run</th><th>threshold</th><th>exit</th><th>outcome</th>"
        "<th>contradiction</th><th>duplicate</th><th>noise</th>"
        "<th>loss</th><th>improved</th><th>degraded</th><th>deferred</th>"
        "<th>cost</th><th>break even</th></tr>"
    )
    return f"<table>{header}{''.join(rows)}</table>"


def _verdicts_of(run: dict) -> dict:
    """FR-10's verdict counts for the first fixture that has them."""
    for summary in (run.get("query_comparison") or {}).values():
        return summary.get("counts", {})
    return {}


def _money(value) -> str:
    return "-" if value is None else f"{value:.6f}"


def loss_chart(runs: list[dict], width: int = 520, height: int = 260) -> str:
    """Critical information loss by stratum, as inline SVG.

    Grouped by stratum rather than by run, so the comparison a reader makes
    first is the one the project is about: at a given setting, do the two
    strata lose at the same rate?
    """
    charted = [run for run in runs if run.get("loss_by_stratum")]
    if not charted:
        return (
            "<p>No run has recorded loss by stratum yet. "
            "Save a run to populate this chart.</p>"
        )

    strata = [
        stratum for stratum in STRATA_ORDER
        if any(stratum in run["loss_by_stratum"] for run in charted)
    ]
    left, bottom, top = 56, 40, 24
    plot_height = height - bottom - top
    group_width = (width - left - 16) / max(len(strata), 1)
    bar_width = group_width / (len(charted) + 1)

    parts = [
        f'<svg width="{width}" height="{height}" role="img" '
        f'aria-label="Critical information loss by orthography stratum">'
    ]
    # A gridline at every tenth, so a reader can read a bar without a tooltip.
    for step in range(0, 11, 2):
        fraction = step / 10
        y = top + plot_height * (1 - fraction)
        parts.append(
            f'<line x1="{left}" y1="{y:.1f}" x2="{width - 16}" y2="{y:.1f}" '
            f'stroke="#d9d9d9" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{left - 8}" y="{y + 4:.1f}" text-anchor="end" '
            f'font-size="11" fill="#444">{fraction:.1f}</text>'
        )

    for group, stratum in enumerate(strata):
        base = left + group * group_width
        for index, run in enumerate(charted):
            rate = run["loss_by_stratum"].get(stratum)
            if rate is None:
                continue
            bar_height = plot_height * rate
            x = base + bar_width * (index + 0.5)
            y = top + plot_height - bar_height
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_width:.1f}" '
                f'height="{bar_height:.1f}" fill="{_shade(index)}">'
                f'<title>{_escape(run["source_file"])}: {rate:.2f}</title>'
                f'</rect>'
            )
            parts.append(
                f'<text x="{x + bar_width / 2:.1f}" y="{y - 4:.1f}" '
                f'text-anchor="middle" font-size="11" fill="#222">'
                f'{rate:.2f}</text>'
            )
        parts.append(
            f'<text x="{base + group_width / 2:.1f}" y="{height - 16}" '
            f'text-anchor="middle" font-size="12" fill="#222">'
            f'{_escape(stratum.replace("_transcription", ""))}</text>'
        )

    parts.append("</svg>")
    legend = " ".join(
        f'<span style="border-left:12px solid {_shade(i)};padding-left:6px;'
        f'margin-right:14px">{_escape(run["source_file"])} '
        f'(threshold {_escape(run.get("prune_threshold", "?"))})</span>'
        for i, run in enumerate(charted)
    )
    return f'{"".join(parts)}<p class="legend">{legend}</p>'


def _shade(index: int) -> str:
    """Bar colors, distinguishable without relying on hue alone."""
    palette = ("#4c6ef5", "#f08c00", "#2f9e44", "#862e9c")
    return palette[index % len(palette)]


def _escape(value) -> str:
    """Escape text for HTML. Fixture text reaches this page."""
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def render_page(runs: list[dict]) -> str:
    """The whole page. One file, no external asset, no script."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>KeepCheck measurements</title>
<style>
body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #222; }}
table {{ border-collapse: collapse; margin: 1rem 0; font-size: 0.9rem; }}
th, td {{ border: 1px solid #ccc; padding: 0.35rem 0.6rem;
  text-align: right; }}
th:first-child, td:first-child, td:nth-child(4) {{ text-align: left; }}
th {{ background: #f2f2f2; }}
.note {{ color: #555; font-size: 0.85rem; max-width: 46rem; }}
.legend {{ font-size: 0.85rem; color: #444; }}
</style>
</head>
<body>
<h1>KeepCheck measurements</h1>
<p class="note">Read-only view of saved runs (FR-11). Bound to loopback and
behind a token because the figures are derived from caller records.</p>

<h2>Critical information loss by orthography stratum (NFR-09)</h2>
<p class="note">An aggregate loss figure averages away the question the
project set out to answer. Two bars beside each other answer it; one cannot.
A rate of zero means the setting destroyed nothing in that stratum.</p>
{loss_chart(runs)}

<h2>Runs</h2>
<p class="note">Contradiction, duplicate and noise are per-class accuracy.
Improved, degraded and deferred are the FR-10 verdicts on the same question
asked of both stores. Cost is a rate-card estimate over approximate token
counts; no provider call has been billed.</p>
{metrics_table(runs)}
</body>
</html>
"""


class DashboardHandler(BaseHTTPRequestHandler):
    """Serves the page on GET. Every other method is simply not implemented.

    BaseHTTPRequestHandler answers 501 for a method it has no handler for, so
    the read-only property needs 405 stated explicitly to be reported as "not
    allowed here" rather than "not built yet".
    """

    server_version = "KeepCheckDashboard/1.0"

    def __init__(self, token: str, results_dir: str, *args, **kwargs) -> None:
        self._token = token
        self._results_dir = results_dir
        super().__init__(*args, **kwargs)

    def do_GET(self) -> None:  # noqa: N802 - the base class names it
        parsed = urlparse(self.path)
        if not self._authorized(parsed.query):
            self._send(
                403, "text/plain",
                "forbidden: a valid token is required",
            )
            return
        if parsed.path not in ("/", "/index.html"):
            self._send(404, "text/plain", "not found")
            return
        self._send(
            200, "text/html; charset=utf-8",
            render_page(load_runs(self._results_dir)),
        )

    def do_POST(self) -> None:  # noqa: N802
        self._reject_write()

    def do_PUT(self) -> None:  # noqa: N802
        self._reject_write()

    def do_DELETE(self) -> None:  # noqa: N802
        self._reject_write()

    def do_PATCH(self) -> None:  # noqa: N802
        self._reject_write()

    def _reject_write(self) -> None:
        """405, naming the allowed methods, for anything that would write."""
        self.send_response(405)
        self.send_header("Allow", "GET")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _authorized(self, query: str) -> bool:
        """Compare the presented token in constant time.

        Checked before the path, so an unauthorized caller cannot learn which
        paths exist by comparing a 403 against a 404.
        """
        presented = self.headers.get(TOKEN_HEADER, "")
        if not presented:
            presented = (parse_qs(query).get("token") or [""])[0]
        return hmac.compare_digest(presented, self._token)

    def _send(self, status: int, content_type: str, body: str) -> None:
        encoded = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(encoded)))
        # The page is built from local files and carries no third-party asset,
        # so everything external can be refused outright.
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(encoded)

    def log_message(self, fmt: str, *args) -> None:
        """Log the request line without the query, which carries the token.

        The default handler writes the full path to stderr, which would put
        the token in the console and in any captured output.
        """
        super().log_message(fmt, *(_redact(arg) for arg in args))


def _redact(arg):
    """Replace a query string with a marker, keeping the rest of the line.

    Dropping everything after the question mark would also drop the protocol
    and the status, which is the part of a log line that is worth having.
    """
    text = str(arg)
    if "?" not in text:
        return arg
    head, _, tail = text.partition("?")
    _query, space, rest = tail.partition(" ")
    return f"{head}?<token redacted>{space}{rest}"


def build_server(
    port: int = DEFAULT_PORT,
    results_dir: str = RESULTS_DIR,
    token: str | None = None,
) -> tuple[ThreadingHTTPServer, str]:
    """Bind the dashboard to loopback and return it with its token."""
    issued = token or secrets.token_urlsafe(24)
    handler = partial(DashboardHandler, issued, results_dir)
    return ThreadingHTTPServer((LOOPBACK, port), handler), issued


def startup_banner(
    host: str, port: int, token: str, results_dir: str
) -> str:
    """What the console says when the dashboard starts.

    Separated from the loop so it can be asserted on. The banner states two
    properties a reader has to take on trust otherwise -- that the socket is
    on loopback and that writes are refused -- and this project has had more
    defects in what it reported than in what it did.
    """
    return "\n".join((
        f"  dashboard          http://{host}:{port}/?token={token}",
        f"  bound to           {host} only, not 0.0.0.0",
        f"  results from       {results_dir}",
        "  read only          GET returns the page; writes answer 405",
        "  stop with          Ctrl-C",
    ))


def serve(port: int = DEFAULT_PORT, results_dir: str = RESULTS_DIR) -> None:
    """Run the dashboard until interrupted, printing the URL to open."""
    httpd, token = build_server(port, results_dir)
    host, bound = httpd.server_address[0], httpd.server_address[1]
    print(startup_banner(host, bound, token, results_dir))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print()
        print("  stopped")
    finally:
        httpd.server_close()
