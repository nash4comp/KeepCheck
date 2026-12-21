# Tests that the committed results table agrees with the runs behind it.
"""The results table against its baselines.

The report quotes figures from results/summary.md. That file is generated,
but it is also committed, and a committed generated file is one an editor can
change without rerunning anything. Nothing in the repository would notice: the
table would still parse, still look like a measurement, and no longer be one.

So these read the baseline records and the table and compare them. The
records are the measurement; the table is a rendering of it, and a rendering
that disagrees with its source is the defect this file exists to catch.

Timing and memory are deliberately not checked. They are the median of three
runs on whatever machine produced them, so a figure measured here would differ
from the committed one for a legitimate reason.
"""

from __future__ import annotations

import csv
import json
import re

import pytest

from acceptance import criteria

# Test level: the subject is the shipped results table (FR-14).
pytestmark = pytest.mark.system

# Which row of the table answers which hypothesis. The thresholds themselves are
# not repeated here: they live in section 10 of the architecture document, and a
# second copy in a test is how a table comes to be checked against the wrong
# number while every test still passes.
HYPOTHESIS_ROWS = {
    "H1": "Contradiction resolution accuracy",
    "H2": "Critical information loss, overall",
    "H3": "Break-even",
}

FIXTURE = "pilot-100"


@pytest.fixture
def baselines(repo_root) -> dict[str, dict]:
    directory = repo_root / "results" / "baselines"
    return {
        name: json.loads(
            (directory / f"{FIXTURE}-threshold-{name}.json").read_text(
                encoding="utf-8"
            )
        )
        for name in ("none", "low")
    }


@pytest.fixture
def table(repo_root) -> dict[str, tuple[str, str]]:
    """The summary table, as metric to value and basis."""
    text = (repo_root / "results" / "summary.md").read_text(encoding="utf-8")
    body = text.split("## Output legibility", 1)[0]
    rows: dict[str, tuple[str, str]] = {}
    for line in body.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 4 and not cells[0].startswith("-"):
            rows[cells[0]] = (cells[2], cells[3])
    rows.pop("Metric", None)
    return rows


def test_the_table_was_parsed_at_all(table):
    """A parse that found nothing would satisfy every check below."""
    assert len(table) >= 18


def test_the_scores_in_the_table_are_the_scores_that_were_measured(
    table, baselines
):
    scores = baselines["none"]["scores"][FIXTURE]
    pairs = {
        "Contradiction resolution accuracy":
            scores["contradiction_resolution_accuracy"],
        "Critical information loss, overall":
            scores["critical_information_loss"],
        "Duplicate reduction": scores["duplicate_reduction"],
        "Noise pruning": scores["noise_pruning"],
    }

    for metric, measured in pairs.items():
        assert table[metric][0] == f"{measured:.2f}", metric


def test_the_stratum_rows_match_both_runs(table, baselines):
    """The pair the whole fairness argument rests on."""
    default = baselines["none"]["loss_by_stratum"]
    raised = baselines["low"]["loss_by_stratum"]

    assert table["Loss, conventional, default threshold"][0] == (
        f"{default['conventional_transcription']:.2f}"
    )
    assert table["Loss, unconventional, default threshold"][0] == (
        f"{default['unconventional_transcription']:.2f}"
    )
    assert table["Loss, conventional, one notch above"][0] == (
        f"{raised['conventional_transcription']:.2f}"
    )
    assert table["Loss, unconventional, one notch above"][0] == (
        f"{raised['unconventional_transcription']:.2f}"
    )


def test_the_disparity_is_taken_from_the_unrounded_rates(table, baselines):
    """Dividing the printed rates gives 4.7; the measured ratio is 5.0.

    Both displayed rates are correctly rounded and their quotient is not,
    because the rounding does not cancel. A reader cannot check this from the
    table, so the table has to be right about it.
    """
    raised = baselines["low"]["loss_by_stratum"]
    ratio = (
        raised["unconventional_transcription"]
        / raised["conventional_transcription"]
    )
    stated = re.search(
        r"([\d.]+) times", table["Loss, unconventional, one notch above"][1]
    )

    assert stated, table["Loss, unconventional, one notch above"][1]
    assert float(stated.group(1)) == pytest.approx(ratio, abs=0.05)
    assert float(stated.group(1)) != pytest.approx(4.7, abs=0.05)


def test_the_query_counts_match_and_add_up(table, baselines):
    comparison = baselines["none"]["query_comparison"][FIXTURE]
    counts = comparison["counts"]

    assert table["Queries improved"][0].startswith(str(counts["improved"]))
    assert table["Queries unchanged"][0] == str(counts["unchanged"])
    assert table["Queries deferred"][0] == str(counts["deferred"])
    assert table["Queries degraded"][0] == str(counts["degraded"])
    assert sum(counts.values()) == comparison["queries"]


def test_no_deletion_went_unrecorded(table, baselines):
    """FR-06 and NFR-04 in one number, which has to be zero."""
    comparison = baselines["none"]["query_comparison"][FIXTURE]

    assert comparison["unaccounted"] == 0
    assert table["Deletions without a record"][0] == "0"


def test_each_hypothesis_verdict_follows_from_its_figure(table):
    """The verdict is derived, so a shortfall cannot print as a pass.

    This asserts the rule, not the outcome. A run that failed a hypothesis
    should still produce a table, and that table should say so.
    """
    for hypothesis_id, metric in HYPOTHESIS_ROWS.items():
        value, basis = table[metric]
        claimed = basis.endswith("met") and "NOT MET" not in basis
        measured = float(value.split()[0])
        assert claimed == criteria()[hypothesis_id].holds(measured), metric


def test_the_csv_and_the_table_carry_the_same_rows(repo_root, table):
    """Two renderings of one measurement, which can drift apart."""
    with (repo_root / "results" / "summary.csv").open(
        encoding="utf-8", newline=""
    ) as handle:
        rows = list(csv.DictReader(handle))

    assert len(rows) == len(table)
    for row in rows:
        assert row["metric"] in table, row["metric"]
        assert table[row["metric"]][0] == row["value"], row["metric"]


def test_the_cost_is_labeled_an_estimate_everywhere_it_appears(
    repo_root, table
):
    """No figure derived from an approximation may read as a billing."""
    text = (repo_root / "results" / "summary.md").read_text(encoding="utf-8")

    assert "estimate, not a billing" in text
    assert "no provider call has been made" in text
    for metric in ("Cost per session", "Break-even"):
        row = [
            line for line in text.splitlines()
            if line.startswith(f"| {metric}")
        ][0]
        assert "Quantitative (estimate)" in row, metric


def test_the_legibility_assessment_states_a_verdict_per_criterion(repo_root):
    """The qualitative measure, which has to be as checkable as the rest."""
    text = (repo_root / "results" / "summary.md").read_text(encoding="utf-8")
    section = text.split("## Output legibility", 1)[1]
    verdicts = re.findall(r"^\| \d \|.*?\| (Met|Partly met|Not met) \|",
                          section, re.M)

    assert len(verdicts) == 4
    assert "Partly met" in verdicts, "an assessment that passes itself"
