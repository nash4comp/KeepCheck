# Checks that the committed test summary still describes the suite that exists.
"""The test summary report against the suite it claims to describe.

results/test-summary.md is committed and submitted, so it can fall out of step
with the suite the moment a test is added. Rather than regenerate it here,
which would mean running pytest from inside pytest, these tests compare the
published counts against what this very run collected: conftest records every
test's declared level during collection, so the numbers are already available.

They also exercise the generator's refusal. A report whose level counts do not
account for the whole suite is a claim rather than a count, and the generator
is supposed to write nothing at all in that case.
"""

from __future__ import annotations

import json

import pytest

from conftest import LEVELS, REPO_ROOT, declared_levels
from make_test_summary import DESTINATION, BASELINE, FIXTURE, main, verdicts

# Test level: the subject is the shipped test summary report (FR-14).
pytestmark = pytest.mark.system


@pytest.fixture(scope="module")
def report() -> str:
    return DESTINATION.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def whole_suite() -> dict[str, tuple[str, int]]:
    """Every collected file with its level and case count, or skip.

    declared_levels holds what this invocation collected, which is the whole
    suite under `pytest` and one file under `pytest tests/x.py`. Comparing a
    partial collection against a report that describes the whole suite would
    fail for the wrong reason, so the comparison is skipped unless every test
    file on disk was collected.
    """
    per_file: dict[str, list] = {}
    for node, levels in declared_levels.items():
        name = node.split("::", 1)[0]
        entry = per_file.setdefault(name, [levels[0], 0])
        entry[1] += 1

    on_disk = {
        f"tests/{path.name}"
        for path in sorted((REPO_ROOT / "tests").glob("test_*.py"))
    }
    missing = on_disk - set(per_file)
    if missing:
        pytest.skip(
            f"partial collection: {len(missing)} test files were not collected."
            " Run the whole suite to check the report against it."
        )
    return {name: (level, count) for name, (level, count) in per_file.items()}


@pytest.fixture(scope="module")
def counts(whole_suite) -> dict[str, int]:
    tally = {level: 0 for level in LEVELS}
    for levels in declared_levels.values():
        for level in levels:
            tally[level] += 1
    return tally


def test_the_report_states_the_level_counts_this_suite_has(report, counts):
    for level, count in counts.items():
        assert f"| {level} | {count} |" in report, f"{level}: expected {count}"


def test_the_report_states_the_total(report, whole_suite):
    assert f"| **Total** | **{len(declared_levels)}** |" in report


def test_the_report_lists_every_test_file_with_its_level_and_count(report, whole_suite):
    """File, level and count on one row, so a right number under the wrong file fails."""
    for name, (level, count) in whole_suite.items():
        row = f"| `{name}` | {level} | {count} |"
        assert row in report, row
    assert f"| **{len(whole_suite)} files** | | **{len(declared_levels)}** |" in report


def test_the_report_states_each_hypothesis_and_a_derived_verdict(report):
    """The verdicts must come from the figures, not from the last time anyone looked."""
    scores = json.loads(BASELINE.read_text(encoding="utf-8"))
    for hypothesis_id, threshold, measured, verdict in verdicts():
        row = f"| {hypothesis_id} | {threshold} | {measured} | {verdict} |"
        assert row in report, row
    assert scores["scores"][FIXTURE]  # the baseline the verdicts were read from


def test_the_report_says_no_provider_call_is_made(report):
    """The one scope exclusion a reader is most likely to assume away."""
    assert "No provider call is made" in report
    assert "NFR-07" in report and "NFR-05" in report


def test_the_generator_refuses_when_the_levels_do_not_account_for_the_suite(
    monkeypatch, capsys
):
    """A test carrying no level, or two, must stop the report being written.

    The refusal runs before the coverage run, so this costs five stubbed calls
    rather than a minute of pytest.
    """
    import make_test_summary

    before = DESTINATION.read_text(encoding="utf-8")

    def stub(level):
        # The whole suite holds 10; the levels between them account for 9.
        return (10, {"tests/x.py": 10}) if level is None else (2, {"tests/x.py": 2})

    monkeypatch.setattr(make_test_summary, "collect", stub)

    assert main() == 1
    assert "refusing to write" in capsys.readouterr().err
    assert DESTINATION.read_text(encoding="utf-8") == before


def test_the_generator_refuses_to_describe_a_run_that_failed(monkeypatch, capsys):
    """A committed report is a baseline, and a baseline is a run that passed.

    The committed copy said FAILURES PRESENT for the whole of v0.4.0. It was
    generated while three tests were failing, those were fixed, the suite went
    green, and the stale verdict was committed with the fix: every other check
    here reads counts and levels, and the outcome line is neither.

    Nothing was wrong with the generator. It reported what it saw. What was
    wrong was keeping the report of a broken run, in the directory whose
    README says it holds the measurement that backs a release.

    A test asserting the word instead would not work. The report's verdict
    would then depend on a test that depends on the report's verdict, and
    FAILURES PRESENT would be a state the generator could never write its way
    out of. Refusing leaves the previous report in place, which is the state
    worth returning to.
    """
    import make_test_summary

    before = DESTINATION.read_text(encoding="utf-8")

    def levels(level):
        # The levels account for the whole suite, so the earlier refusal is
        # not what stops this one.
        return (8, {"tests/x.py": 8}) if level is None else (2, {"tests/x.py": 2})

    monkeypatch.setattr(make_test_summary, "collect", levels)
    monkeypatch.setattr(
        make_test_summary,
        "pytest",
        lambda *args: "F.......\n2 failed, 6 passed in 30.00s\n"
        "TOTAL                               1341     22    98%\n"
        "2 failed, 6 passed in 30.00s\n",
    )

    assert main() == 1
    assert "refusing to write" in capsys.readouterr().err
    assert DESTINATION.read_text(encoding="utf-8") == before
