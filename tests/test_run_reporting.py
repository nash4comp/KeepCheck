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

import pytest

from orchestrator.__main__ import main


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
    assert "subjects left for review           2" in out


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
    """A threshold that destroys a must-keep item fails the run, loudly."""
    from scorer import MustKeepLost

    with pytest.raises(MustKeepLost):
        run_cli(capsys, ["--prune-threshold", "high"])
