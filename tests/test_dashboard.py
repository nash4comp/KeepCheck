# Tests for the dashboard (M10): read-only, loopback only, token required.
"""Tests for the dashboard.

Most of these assert negatives, because what the dashboard must not do is
what matters. It shows caller records -- names, addresses, allergies -- and
a measurement tool has no business exposing those on a network interface or
accepting a request that could change what it is showing.

The server is started on an ephemeral port in a thread and torn down, so
these run the real socket and the real handler rather than a stub. A test
that only called the render functions would say nothing about the binding,
the token, or the methods, which are three of the four things worth checking.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

from dashboard import (
    LOOPBACK,
    TOKEN_HEADER,
    build_server,
    load_runs,
    loss_chart,
    metrics_table,
    render_page,
    startup_banner,
)

# Test level: the subject is one module's request handling (FR-14).
pytestmark = pytest.mark.unit

COMPLETED_RUN = {
    "source_file": "run-none.json",
    "prune_threshold": "none",
    "exit_code": 0,
    "scores": {
        "pilot-100": {
            "contradiction_resolution_accuracy": 0.9,
            "duplicate_reduction": 0.8,
            "noise_pruning": 22 / 30,
            "critical_information_loss": 0.0,
            "loss_by_stratum": {
                "conventional_transcription": 0.0,
                "unconventional_transcription": 0.0,
            },
        }
    },
    "loss_by_stratum": {
        "conventional_transcription": 0.0,
        "unconventional_transcription": 0.0,
    },
    "query_comparison": {
        "pilot-100": {
            "counts": {
                "improved": 35, "unchanged": 39,
                "deferred": 4, "degraded": 22,
            }
        }
    },
    "cost": {"total_cost": 0.003481, "break_even_sessions": 22},
}

STOPPED_RUN = {
    "source_file": "run-low.json",
    "prune_threshold": "low",
    "exit_code": 2,
    "stopped_by": "must-keep item lost",
    "loss_by_stratum": {
        "conventional_transcription": 1 / 15,
        "unconventional_transcription": 5 / 15,
    },
}


@pytest.fixture
def server(tmp_path):
    """A running dashboard over a results directory, on an ephemeral port."""
    for run in (COMPLETED_RUN, STOPPED_RUN):
        (tmp_path / run["source_file"]).write_text(
            json.dumps(run), encoding="utf-8"
        )
    httpd, token = build_server(port=0, results_dir=str(tmp_path))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    host, port = httpd.server_address
    yield f"http://{host}:{port}", token, httpd
    httpd.shutdown()
    httpd.server_close()
    thread.join(timeout=5)


def request(url: str, method: str = "GET", headers: dict | None = None):
    """Make one request and return the status and the body."""
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return response.status, response.read().decode("utf-8"), response
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace"), error


# -- the four properties the design states ---------------------------------


def test_a_request_with_the_token_returns_the_page(server):
    base, token, _httpd = server
    status, body, _ = request(f"{base}/?token={token}")

    assert status == 200
    assert "<table>" in body
    assert "<svg" in body


def test_a_request_without_a_token_is_refused(server):
    """403, not a redirect and not a login page: nothing to log in to."""
    base, _token, _httpd = server

    assert request(f"{base}/")[0] == 403


def test_a_request_with_the_wrong_token_is_refused(server):
    base, _token, _httpd = server

    assert request(f"{base}/?token=not-the-token")[0] == 403


def test_the_token_may_travel_in_a_header_instead_of_the_url(server):
    """A URL with a token in it ends up in shell history and screenshots."""
    base, token, _httpd = server
    status, _body, _ = request(f"{base}/", headers={TOKEN_HEADER: token})

    assert status == 200


def test_the_server_binds_to_loopback_and_nothing_else(server):
    """The figures come from caller records, so no interface but this one."""
    _base, _token, httpd = server

    assert httpd.server_address[0] == LOOPBACK
    assert LOOPBACK == "127.0.0.1"


@pytest.mark.parametrize("method", ["POST", "PUT", "DELETE", "PATCH"])
def test_every_write_method_is_refused(server, method):
    """Read-only, and 405 rather than 501: not allowed, not merely absent."""
    base, token, _httpd = server
    status, _body, response = request(f"{base}/?token={token}", method=method)

    assert status == 405
    assert response.headers.get("Allow") == "GET"


# -- what the page does and does not contain -------------------------------


def test_the_page_does_not_print_the_token(server):
    """The page is the thing most likely to be screenshotted."""
    base, token, _httpd = server
    _status, body, _ = request(f"{base}/?token={token}")

    assert token not in body


def test_an_unknown_path_is_not_found_only_once_authorized(server):
    """Authorization is checked first, so a 404 cannot be used to map paths."""
    base, token, _httpd = server

    assert request(f"{base}/secret")[0] == 403
    assert request(f"{base}/secret?token={token}")[0] == 404


def test_the_page_refuses_every_external_resource(server):
    """Nothing here is loaded from anywhere, so nothing needs to be allowed."""
    base, token, _httpd = server
    _status, _body, response = request(f"{base}/?token={token}")

    assert "default-src 'none'" in response.headers["Content-Security-Policy"]


# -- reading saved runs ----------------------------------------------------


def test_runs_are_read_newest_first(tmp_path):
    import os
    import time

    first = tmp_path / "old.json"
    second = tmp_path / "new.json"
    first.write_text("{}", encoding="utf-8")
    second.write_text("{}", encoding="utf-8")
    os.utime(first, (time.time() - 60, time.time() - 60))

    assert [run["source_file"] for run in load_runs(tmp_path)] == [
        "new.json", "old.json",
    ]


def test_a_file_that_will_not_parse_is_skipped_not_fatal(tmp_path):
    """A half-written record must not stop the rest from being read."""
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "good.json").write_text("{}", encoding="utf-8")

    assert [run["source_file"] for run in load_runs(tmp_path)] == ["good.json"]


def test_a_missing_results_directory_reads_as_no_runs(tmp_path):
    assert load_runs(tmp_path / "absent") == []


# -- the table and the chart -----------------------------------------------


def test_a_stopped_run_is_shown_as_stopped_not_as_zero(tmp_path):
    """A run that produced no score must not read as one that scored nothing.

    Same distinction the scorer draws between an unmeasured class and a failed
    one, carried into the view.
    """
    html = metrics_table([STOPPED_RUN])

    assert "must-keep item lost" in html
    assert "<td>-</td>" in html


def test_the_table_shows_both_halves_of_the_result(tmp_path):
    """Loss and gain on one row, or a reader sees only what was destroyed."""
    html = metrics_table([COMPLETED_RUN])

    assert "<td>35</td>" in html
    assert "<td>22</td>" in html


def test_the_chart_draws_one_bar_per_run_per_stratum():
    """Two runs, two strata, four bars. Grouped so the strata sit together."""
    svg = loss_chart([COMPLETED_RUN, STOPPED_RUN])

    assert svg.count("<rect") == 4
    assert "0.33" in svg
    assert "0.07" in svg


def test_the_chart_says_so_when_there_is_nothing_to_draw():
    """An empty chart area with no explanation reads as a broken page."""
    assert "No run has recorded loss by stratum" in loss_chart([])


def test_fixture_text_cannot_inject_markup_into_the_page():
    """Caller wording reaches this page by way of the run records."""
    html = metrics_table([{
        "source_file": "<script>alert(1)</script>.json",
        "prune_threshold": "none",
        "exit_code": 0,
    }])

    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_the_page_renders_with_no_runs_at_all():
    """A first-time reader gets a page saying what to do, not an error."""
    html = render_page([])

    assert "No saved runs" in html
    assert "--save" in html


def test_baselines_are_read_alongside_the_ad_hoc_runs(tmp_path):
    """The figures a report cites live in baselines, so the view shows them.

    Globbing only the top level would leave the one set of runs the dashboard
    exists to display as the one set it could not reach.
    """
    (tmp_path / "baselines").mkdir()
    (tmp_path / "baselines" / "pinned.json").write_text("{}", encoding="utf-8")
    (tmp_path / "scratch.json").write_text("{}", encoding="utf-8")

    found = {run["source_file"] for run in load_runs(tmp_path)}
    assert found == {"baselines/pinned.json", "scratch.json"}


def test_the_startup_banner_states_the_loopback_and_read_only_claims():
    """Two properties a reader takes on trust unless the console says them."""
    banner = startup_banner("127.0.0.1", 8765, "secret-token", "results")

    assert "http://127.0.0.1:8765/?token=secret-token" in banner
    assert "bound to           127.0.0.1 only, not 0.0.0.0" in banner
    assert "writes answer 405" in banner


def test_a_run_missing_a_stratum_is_skipped_not_drawn_as_zero():
    """A stratum a run never measured gets no bar, not a bar at zero.

    Real whenever two fixtures are charted together: sample-001 plants only
    conventional transcriptions, pilot-100 plants both. Drawing the stratum
    the first never measured as zero would show it as a perfect result.
    """
    partial = dict(STOPPED_RUN, source_file="one-stratum.json")
    partial["loss_by_stratum"] = {"conventional_transcription": 0.2}
    svg = loss_chart([partial, STOPPED_RUN])

    # Three bars, not four: the partial run contributes to one stratum only.
    assert svg.count("<rect") == 3


def test_the_cli_passes_the_port_and_results_directory_through(monkeypatch):
    """Argument wiring, without starting a socket that has to be torn down."""
    from dashboard import __main__ as entry

    seen = {}
    monkeypatch.setattr(
        entry, "serve", lambda port, results: seen.update(
            port=port, results=results
        )
    )

    assert entry.main(["--port", "0", "--results", "elsewhere"]) == 0
    assert seen == {"port": 0, "results": "elsewhere"}


def test_the_documented_entry_point_runs_from_a_fresh_clone(repo_root):
    """NFR-07. The README's command has to work without PYTHONPATH set.

    The module lives under src/, which is not on the path of a fresh clone,
    so `python -m dashboard` fails there with No module named dashboard. A
    reader following the README verbatim would hit that, and the instruction
    to set PYTHONPATH differs by shell.
    """
    result = subprocess.run(
        [sys.executable, "-I", "run_dashboard.py", "--help"],
        cwd=repo_root,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert "run_dashboard.py" in result.stdout
