# Black-box tests for run reporting and the CLI: what a reader is told.
"""Tests for the reporting layer.

This layer earned its own tests. Two of the defects found during Unit 5 were in
reporting rather than in results: a declined subject printed under a heading
that read as deletion, and a class the fixture had planted nothing of printed as
zero, which is indistinguishable from a class that was measured and failed
completely. Both produced correct answers and told the reader something false,
which in a project whose output is a measurement is the worse kind of fault.

So these assert on the text. They are regression tests for those two defects and
a guard on the exit code, which is the one part of the output a script reads.
"""

from __future__ import annotations

import json

import pytest

from cost_meter import CostReport, Rates, RatesUnavailable
from model_adapter import UsageReport
from orchestrator import EXIT_BUDGET, EXIT_LOST, EXIT_OK, render_cost
from orchestrator.__main__ import main

# Test level: the subject is what the delivered command prints and exits with (FR-14).
pytestmark = pytest.mark.system


def run_cli(capsys, argv: list[str]) -> tuple[int, str]:
    """Run the CLI against the real fixtures and return its code and output."""
    code = main(argv + ["--root", "."])
    return code, capsys.readouterr().out


def test_a_full_run_exits_zero_and_names_every_stage(capsys):
    """Each stage heading carries its module and the requirement it serves."""
    code, out = run_cli(capsys, [])

    assert code == 0
    for module in ("M3", "M4", "M5", "M6", "M7", "M8"):
        assert f"=== {module}:" in out
    assert "FR-01" in out and "FR-08" in out and "NFR-06" in out
    assert "exit code          0" in out


def test_a_declined_subject_is_not_printed_as_a_deletion(capsys):
    """Regression. needs_review used to print under the tombstone heading.

    A reader of that output would conclude the pipeline had deleted a reading
    it had in fact declined to choose between, which inverts the behavior the
    project is arguing for.
    """
    _, out = run_cli(capsys, ["--fixtures", "sample-002"])

    review_heading = "left for review, no reading touched (FR-04)"
    assert review_heading in out
    assert "tombstones" not in out.split(review_heading)[0].splitlines()[-1]
    # Claims, not subjects: one unsettlable subject leaves both readings for
    # review. The old wording read as either at one subject and plainly wrong
    # once pilot-100 declined four of them.
    assert "claims left for review             2" in out


def test_a_class_with_nothing_planted_is_not_printed_as_zero(capsys):
    """Regression. An unmeasured class must not read as a total failure."""
    _, out = run_cli(capsys, ["--fixtures", "sample-002"])

    assert "n/a (none planted)" in out
    assert "duplicate reduction                0.00" not in out


def test_an_unset_ceiling_is_distinguishable_from_a_ceiling_of_zero(capsys):
    """Printing 0 for an absent ceiling would claim a limit nobody set."""
    _, out = run_cli(capsys, [])

    assert "token ceiling      not set" in out
    assert "iteration ceiling  not set" in out


def test_an_aborted_run_exits_non_zero_and_says_why(capsys):
    """The exit code is the part a script reads; the reason is for a person."""
    code, out = run_cli(capsys, ["--token-ceiling", "1"])

    assert code == 1
    assert "ABORTED" in out
    assert "token ceiling 1 exceeded" in out
    assert "exit code          1" in out


def test_an_aborted_run_says_that_nothing_was_written(capsys):
    """A partial fixture has to be marked as partial, not left to be guessed."""
    _, out = run_cli(capsys, ["--token-ceiling", "1"])

    assert "stopped before M7" in out
    assert "nothing durable was written" in out
    assert "fixtures stopped   1" in out


def test_a_named_fixture_runs_alone(capsys):
    """Selecting one fixture must not quietly run the others as well."""
    _, out = run_cli(capsys, ["--fixtures", "sample-002"])

    assert "### sample-002" in out
    assert "### sample-001" not in out
    assert "fixtures requested 1" in out


def test_the_prune_threshold_reaches_the_run(capsys):
    """A threshold that destroys a must-keep item fails the run, loudly.

    The scorer still raises; M1 now catches it and reports it. "Loudly" is a
    non-zero exit and a named reason, not a stack trace, because this outcome
    is the one the NFR-08 sweep is looking for rather than a defect.
    """
    code, out = run_cli(capsys, ["--prune-threshold", "high"])

    assert code == EXIT_LOST
    assert "must-keep item(s) did not survive" in out


def test_the_cost_estimate_prints_the_source_of_its_prices(capsys):
    """A price a reader cannot check is not evidence.

    The URL and the date it was read go on screen beside the figures, not into
    a config file the reader of a report never opens.
    """
    code, out = run_cli(capsys, ["--fixtures", "sample-001", "--cost"])

    assert code == 0
    assert "=== M9: cost estimate (FR-09) ===" in out
    assert "source           https://" in out
    assert "retrieved        2026-" in out


def test_the_cost_output_says_it_is_an_estimate(capsys):
    """Nothing here was billed, and the output has to admit it."""
    _code, out = run_cli(capsys, ["--fixtures", "sample-001", "--cost"])

    assert "rate-card estimate" in out
    assert "no provider call has ever been billed here" in out


def test_the_deterministic_stages_are_priced_at_nothing(capsys):
    """The design claim, on screen: only M4 spends.

    A reader who takes "the rules decide without a model" on trust has only the
    prose. This line is the same claim with a number against it.
    """
    _code, out = run_cli(capsys, ["--fixtures", "sample-001", "--cost"])

    assert "what each stage spent" in out
    for module in ("M5", "M6", "M7"):
        assert f"    {module}  " in out
    assert "only M4 crosses the model boundary" in out


def test_a_run_without_the_cost_flag_prints_no_price(capsys):
    """Cost is opt-in, so the default output stays what Unit 5 photographed."""
    _code, out = run_cli(capsys, ["--fixtures", "sample-001"])

    assert "M9" not in out
    assert "break even" not in out


def test_a_missing_rate_card_stops_the_run_rather_than_guessing(
    capsys, tmp_path
):
    """No price, no cost line. The run fails instead of inventing one."""
    with pytest.raises(RatesUnavailable):
        run_cli(capsys, [
            "--fixtures", "sample-001",
            "--cost",
            "--rates", str(tmp_path / "absent.json"),
        ])


def test_the_saved_record_carries_the_cost_and_its_basis(capsys, tmp_path):
    """A saved run can be read months later, so the basis travels with it."""
    target = tmp_path / "run.json"
    run_cli(capsys, [
        "--fixtures", "sample-001", "--cost", "--save", str(target),
    ])

    record = json.loads(target.read_text(encoding="utf-8"))
    assert record["cost"]["break_even_sessions"] is not None
    assert "estimate" in record["cost"]["basis"]
    assert record["cost"]["rate_source"].startswith("https://")


def test_a_saved_run_without_the_cost_flag_records_no_cost(capsys, tmp_path):
    """Absent, not zero. A run that was not priced has no price."""
    target = tmp_path / "run.json"
    run_cli(capsys, ["--fixtures", "sample-001", "--save", str(target)])

    assert json.loads(target.read_text(encoding="utf-8"))["cost"] is None


def test_a_run_that_never_pays_for_itself_says_so_in_words(capsys):
    """Not a large session count. The distinction is the whole point.

    A store no smaller than the history it replaces is never recovered, and a
    reader shown "9999 sessions" would read a slow payback where there is none.
    """
    render_cost(
        CostReport(
            rates=Rates.load("config/rates.json"),
            usage=UsageReport(calls=1, input_tokens=100, output_tokens=10),
            sessions=0,
            baseline_tokens_per_session=100,
            memory_tokens_per_session=400,
        ),
        {},
    )
    out = capsys.readouterr().out

    assert "never at this size" in out
    assert "per session       not applicable" in out
    assert "-300 tokens" in out


def test_a_lost_must_keep_item_is_reported_not_raised(capsys):
    """NFR-08's measurement, as output a reader can use.

    Raising is the right behavior inside the scorer: no score may be reported
    over a destroyed caller record. But a traceback tells a reader the program
    broke, when what happened is the documented outcome of raising the prune
    threshold. The run still fails; it fails legibly.
    """
    code, out = run_cli(
        capsys, ["--fixtures", "pilot-100", "--prune-threshold", "low"]
    )

    assert code == EXIT_LOST
    assert "=== M1: run stopped (FR-08, NFR-08) ===" in out
    assert "prune threshold    low" in out
    assert "must-keep item(s) did not survive" in out


def test_a_stopped_run_says_nothing_was_physically_removed(capsys):
    """A failed run must not read as data loss. The tombstones are still there."""
    _code, out = run_cli(
        capsys, ["--fixtures", "pilot-100", "--prune-threshold", "low"]
    )

    assert "nothing was physically removed" in out
    assert "FR-06, NFR-04" in out


def test_the_exit_codes_are_three_distinct_outcomes(capsys):
    """Finished, stopped by a ceiling, stopped by a loss. A script reads these."""
    assert {EXIT_OK, EXIT_BUDGET, EXIT_LOST} == {0, 1, 2}

    ok, _out = run_cli(capsys, ["--fixtures", "sample-001"])
    budget, _out = run_cli(
        capsys, ["--fixtures", "sample-001", "--token-ceiling", "1"]
    )
    lost, _out = run_cli(
        capsys, ["--fixtures", "pilot-100", "--prune-threshold", "low"]
    )
    assert (ok, budget, lost) == (EXIT_OK, EXIT_BUDGET, EXIT_LOST)


def test_the_comparison_names_the_four_verdicts(capsys):
    """FR-10 on screen, with deferred kept separate from degraded."""
    code, out = run_cli(capsys, ["--fixtures", "pilot-100", "--compare"])

    assert code == 0
    assert "=== FR-10: the same question, before and after ===" in out
    assert "subjects queried   100" in out
    for verdict in ("improved", "unchanged", "deferred", "degraded"):
        assert f"  {verdict:<18}" in out


def test_the_comparison_says_where_its_questions_came_from(capsys):
    """A query set chosen from the labels would be chosen by the answers."""
    _code, out = run_cli(capsys, ["--fixtures", "pilot-100", "--compare"])

    assert "taken from the original store" in out


def test_every_degraded_subject_shows_the_reading_and_the_reason(capsys):
    """A count of lost answers is not actionable; the reading and reason are."""
    _code, out = run_cli(capsys, ["--fixtures", "sample-001", "--compare"])

    assert "      was: Remarked that the weather was warm." in out
    assert "      why: no reuse value (reuse_value=none)" in out


def test_the_comparison_reports_nothing_unaccounted_for(capsys):
    """The copy-on-write claim, checked on output rather than only in a test."""
    _code, out = run_cli(capsys, ["--fixtures", "pilot-100", "--compare"])

    assert "unaccounted for      0" in out
    assert "NFR-04" in out


def test_a_run_without_the_compare_flag_prints_no_comparison(capsys):
    """Opt-in, like timing and cost, so the default run stays short."""
    _code, out = run_cli(capsys, ["--fixtures", "sample-001"])

    assert "FR-10" not in out


def test_the_saved_record_carries_the_comparison(capsys, tmp_path):
    """A saved run has to hold both halves of the result, not just the loss."""
    target = tmp_path / "run.json"
    run_cli(capsys, ["--fixtures", "pilot-100", "--save", str(target)])

    record = json.loads(target.read_text(encoding="utf-8"))
    counts = record["query_comparison"]["pilot-100"]
    assert counts["queries"] == 100
    assert sum(counts["counts"].values()) == 100
    assert counts["unaccounted"] == 0
