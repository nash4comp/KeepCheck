# Checks that the committed classification report still matches the fixture it describes.
"""The classification report against the fixture and the measured scores.

results/classification.md is committed, so it can fall out of step with the
fixture it describes. These tests recompute the figures from the labels and
check that the published report still states them, and that the equality it
claims between two reported rates and their classification accuracies still
holds.

They also check the thing the report asserts about itself: that labels are
read under the scorer identity. A reporting tool reaching into
fixtures/labels under the pipeline identity would breach NFR-06 as surely as
the pipeline doing it, and a report is an easy place to make that exception
without noticing.
"""

from __future__ import annotations

import json

import pytest

from fixture_store import PIPELINE, FixtureStore, LabelAccessDenied
from make_classification_report import BASELINE, DESTINATION, FIXTURE, gather

# Test level: the subject is the shipped classification report (FR-14).
pytestmark = pytest.mark.system


@pytest.fixture(scope="module")
def report() -> str:
    return DESTINATION.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def computed() -> tuple[dict, list[dict]]:
    return gather()


def test_the_report_states_the_accuracy_the_fixture_yields(report, computed):
    """Every class row in the published report matches a fresh count."""
    tally, _ = computed
    for kind, (correct, planted) in tally.items():
        row = f"| {kind} | {correct} | {planted} | {correct / planted:.2f} |"
        assert row in report, f"{kind}: expected {row!r}"


def test_the_report_states_the_total(report, computed):
    tally, _ = computed
    correct = sum(counts[0] for counts in tally.values())
    planted = sum(counts[1] for counts in tally.values())
    assert f"**{correct}** | **{planted}** | **{correct / planted:.2f}**" in report


def test_the_report_lists_every_item_it_counted_wrong(report, computed):
    """A summary without the items behind it cannot be checked by a reader."""
    _, wrong = computed
    for item in wrong:
        assert item["item_id"] in report, item["item_id"]
    assert f"{len(wrong)} of 100 planted items" in report


def test_the_equality_between_reported_rates_and_classification_still_holds(computed):
    """duplicate_reduction and noise_pruning equal the accuracy beneath them.

    The report draws a conclusion from this equality, so a change that broke it
    would leave the report asserting something untrue. Failing here means the
    rules started recovering or compounding classifier error, which may be an
    improvement; the report is what needs rewriting, not this expectation.
    """
    tally, _ = computed
    scores = json.loads(BASELINE.read_text(encoding="utf-8"))["scores"][FIXTURE]
    for kind, metric in (("duplicate", "duplicate_reduction"), ("noise", "noise_pruning")):
        correct, planted = tally[kind]
        assert scores[metric] == pytest.approx(correct / planted, abs=0.005), metric


def test_contradictions_are_presented_correctly_and_still_resolved_imperfectly(computed):
    """The one reported rate that is not bounded by its classification.

    Pinned because the report's reading of it depends on the two being
    different. If presentation ever drops below 1.00 the shortfall stops being
    attributable to the rule alone.
    """
    tally, _ = computed
    correct, planted = tally["contradiction"]
    scores = json.loads(BASELINE.read_text(encoding="utf-8"))["scores"][FIXTURE]
    assert correct == planted
    assert scores["contradiction_resolution_accuracy"] < 1.0


def test_the_pipeline_identity_is_refused_the_labels_this_report_reads(repo_root):
    """NFR-06 holds for the reporting tool as it does for the pipeline."""
    store = FixtureStore(repo_root, identity=PIPELINE)
    with pytest.raises(LabelAccessDenied):
        store.load_label_fixture(FIXTURE)
