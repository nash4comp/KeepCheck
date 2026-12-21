# Asserts that the system meets the acceptance criteria registered in the specification.
"""Acceptance tests: H1, H2 and H3 (architecture section 10).

Nothing asserted that the project's own hypotheses hold until this file
existed. Twelve of the suite's tests touched them and none of them failed when
one broke. tests/test_results_summary.py checks that the results table states
a verdict its figures support, which is a different question and deliberately
so: a run that falls short must still produce a table, and that table must say
it fell short.

    test_results_summary   is the reporting honest?        passes on a shortfall
    test_acceptance        is what was reported acceptable? fails on a shortfall

Both are needed. One guards the record, the other guards the outcome, and a
project with only the first can report its own failure correctly forever.

These tests run the documented entry point in a separate process, the way the
reader of the README runs it, and read the record it saves. They do not
reassemble the pipeline themselves: an acceptance test that wires its own
system is testing a system nobody ships.

The thresholds come from section 10. None is repeated here, so a threshold
raised in the specification fails these tests rather than passing them by
omission.

What is asserted is that each measurement clears its threshold, never that it
takes a particular value. Pinning 0.90 would turn an improvement into a
failure, and the hypotheses are statements about a bound, not about a figure.

Marked acceptance so the rest of the suite stays runnable while a hypothesis
is legitimately in question:

    pytest -m "not acceptance"

Continuous integration runs them. A project that stops meeting its own stated
criteria should fail its build and not merely note it in a table, so the marker
is an escape hatch for local work and never for the pipeline.
"""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from acceptance import criteria

# Test level: the subject is whether the delivered system meets its stated criteria (FR-14).
pytestmark = pytest.mark.acceptance

FIXTURE = "pilot-100"

# Where each hypothesis's figure sits in the saved record. The metric name
# itself is read from the specification; only its location is local knowledge.
LOCATION = {
    "H1": ("scores", FIXTURE),
    "H2": ("scores", FIXTURE),
    "H3": ("cost",),
}


@pytest.fixture(scope="session")
def measured_run(tmp_path_factory, request) -> dict:
    """One run of the delivered command, saved and read back.

    Session scope because all three hypotheses are answered by the same run.
    Answering them from three runs would let them disagree about how many
    sessions were processed, and a break-even figure from a different run than
    the accuracy figure is not the same measurement.
    """
    root = request.config.rootpath
    destination = tmp_path_factory.mktemp("acceptance") / "run.json"
    result = subprocess.run(
        [
            sys.executable, "-I", "run_pipeline.py",
            "--fixtures", FIXTURE,
            "--cost", "--compare",
            "--save", str(destination),
        ],
        cwd=root,
        capture_output=True,
        text=True,
    )
    record = (
        json.loads(destination.read_text(encoding="utf-8"))
        if destination.exists()
        else {}
    )
    if result.returncode != 0:
        # A run that stops writes no scores, by design: the pipeline refuses to
        # score a run it has declared lost. So the stop is the whole answer and
        # there is no figure to compare. Say which stop it was, rather than
        # letting three tests error on a missing key.
        pytest.fail(
            f"the run did not complete: exit {result.returncode}"
            f", stopped by {record.get('stopped_by', 'an unreported cause')}."
            " No criterion can be assessed from a run that produced no scores."
            f"\n\n{result.stdout[-900:]}"
        )
    return record


def figure(record: dict, hypothesis_id: str) -> float:
    """The measured value a hypothesis is judged on."""
    criterion = criteria()[hypothesis_id]
    section = record
    for key in LOCATION[hypothesis_id]:
        section = section[key]
    value = section[criterion.metric]
    assert value is not None, f"{hypothesis_id}: the run recorded no {criterion.metric}"
    return float(value)


def test_h1_contradictions_are_resolved_accurately_enough(measured_run):
    """H1: the deterministic layer settles contradictions at or above its bound."""
    criterion = criteria()["H1"]
    measured = figure(measured_run, "H1")
    assert criterion.holds(measured), (
        f"H1 requires {criterion.metric} {criterion.operator}"
        f" {criterion.as_written}; measured {measured:.2f}"
    )


def test_h2_no_more_than_the_permitted_share_of_must_keep_items_is_lost(measured_run):
    """H2: loss at the default prune threshold stays within its bound.

    This covers the default threshold only, which is what H2 claims. One notch
    above it loss is neither zero nor even between strata, and section 10.2
    says why that is reported beside H2 rather than folded into it.
    """
    criterion = criteria()["H2"]
    measured = figure(measured_run, "H2")
    assert criterion.holds(measured), (
        f"H2 requires {criterion.metric} {criterion.operator}"
        f" {criterion.as_written}; measured {measured:.2f}"
    )


def test_h3_consolidation_pays_for_itself_within_the_permitted_span(measured_run):
    """H3: the break-even session count stays within its bound.

    An estimate against a published rate card, not an invoice. The threshold is
    still worth asserting: a change that doubled the tokens crossing B4 would
    move this figure, and nothing else in the suite would notice.
    """
    criterion = criteria()["H3"]
    measured = figure(measured_run, "H3")
    assert criterion.holds(measured), (
        f"H3 requires {criterion.metric} {criterion.operator}"
        f" {criterion.as_written}; measured {measured:.0f}"
    )


def test_every_registered_criterion_has_a_test(measured_run):
    """A hypothesis added to section 10 and to no test would pass by omission.

    The specification is the source of truth, so a criterion appearing there
    without a test here is a gap in this file, not in the specification.
    """
    untested = sorted(set(criteria()) - set(LOCATION))
    assert not untested, f"registered but not asserted anywhere: {untested}"


def test_every_criterion_was_answered_by_the_run(measured_run):
    """Each hypothesis must have a figure, not a missing key read as a pass."""
    for hypothesis_id in sorted(criteria()):
        figure(measured_run, hypothesis_id)
