# Tests for the query layer (FR-10): what the same question returns both sides.
"""Tests for the query comparison.

The verdicts carry the weight here. Three of the four are easy to get right
and one is easy to get wrong in a way that would quietly change the results:
a subject the run declined to settle looks, from outside the store, exactly
like a subject it failed to settle. If those two ever share a bucket, the
distinction the whole project argues for disappears from the measurement.
"""

from __future__ import annotations

import pytest

from query import (
    DEFERRED,
    DEGRADED,
    IMPROVED,
    UNACCOUNTED,
    UNCHANGED,
    answer,
    compare,
    subjects,
    summarize,
)

# Test level: the subject is the comparison logic; one test reaches a real run (FR-14).
pytestmark = pytest.mark.unit


def item(item_id: str, subject: str, text: str) -> dict:
    """One stored reading, with the keys the comparison reads."""
    return {"item_id": item_id, "subject_key": subject, "text": text}


def tombstone(item_id: str, reason: str) -> dict:
    return {"item_id": item_id, "deleted": True, "reason": reason}


# -- answering -------------------------------------------------------------


def test_a_store_answers_with_every_reading_it_holds():
    """An agent asking about a subject receives whatever is there."""
    store = [
        item("a", "address", "14 Oak Street"),
        item("b", "address", "220 Pine Avenue"),
        item("c", "phone", "555 0101"),
    ]
    assert answer(store, "address") == ("14 Oak Street", "220 Pine Avenue")


def test_two_identical_readings_are_one_answer():
    """One fact stated twice is still one answer, and the order is not data."""
    store = [
        item("a", "address", "14 Oak Street"),
        item("b", "address", "14 Oak Street"),
    ]
    assert answer(store, "address") == ("14 Oak Street",)


def test_a_subject_the_store_never_held_answers_with_nothing():
    assert answer([], "address") == ()


def test_the_questions_come_from_the_store_not_from_the_labels():
    """No ground truth is read to decide what to ask.

    Deriving the query set from the labels would mean the questions were
    chosen by the same file that holds the answers.
    """
    store = [item("a", "address", "x"), item("b", "phone", "y")]
    assert subjects(store) == ("address", "phone")


# -- verdicts --------------------------------------------------------------


def test_several_readings_becoming_one_is_an_improvement():
    """What consolidation is for: an answer instead of a set to reconcile."""
    original = [
        item("a", "address", "14 Oak Street"),
        item("b", "address", "220 Pine Avenue"),
    ]
    consolidated = [item("b", "address", "220 Pine Avenue")]
    result = compare(
        original, consolidated, [tombstone("a", "superseded by s-2")], set()
    )

    assert [c.verdict for c in result] == [IMPROVED]
    assert result[0].before == ("14 Oak Street", "220 Pine Avenue")
    assert result[0].after == ("220 Pine Avenue",)


def test_an_untouched_subject_is_unchanged():
    original = [item("a", "allergy", "Allergic to peanuts.")]
    result = compare(original, list(original), [], set())

    assert [c.verdict for c in result] == [UNCHANGED]


def test_a_subject_with_no_answer_left_is_degraded():
    """The store cannot answer a question it could answer before."""
    original = [item("a", "small_talk", "Mentioned the weather.")]
    result = compare(
        original, [], [tombstone("a", "no reuse value (reuse_value=none)")],
        set(),
    )

    assert [c.verdict for c in result] == [DEGRADED]
    assert result[0].lost == ("Mentioned the weather.",)


def test_a_declined_subject_is_deferred_and_not_degraded():
    """The distinction the project argues for, kept in the measurement.

    Both readings are still there and the run said so. Counting that as an
    unanswerable subject would make declining indistinguishable from failing,
    which is the mistake this bucket exists to prevent.
    """
    original = [
        item("a", "extension", "Extension is 412."),
        item("b", "extension", "Extension is 421."),
    ]
    result = compare(original, list(original), [], {"a", "b"})

    assert [c.verdict for c in result] == [DEFERRED]
    assert result[0].after == result[0].before


def test_declining_is_read_from_the_rulings_not_from_the_store():
    """From outside, a subject left alone on purpose looks like one forgotten.

    The same two stores are compared twice. Only the run's own rulings differ,
    and the verdict changes, which is the whole reason the rulings are passed
    in rather than inferred.
    """
    original = [
        item("a", "extension", "Extension is 412."),
        item("b", "extension", "Extension is 421."),
    ]
    silent = compare(original, list(original), [], set())
    reported = compare(original, list(original), [], {"a", "b"})

    assert silent[0].verdict == UNCHANGED
    assert reported[0].verdict == DEFERRED


def test_an_unanswerable_subject_is_degraded_even_if_it_was_declined():
    """Intent does not restore an answer.

    A run that both declined a subject and left it unanswerable has destroyed
    it, and reporting that as a deliberate deferral would be the generous
    reading of its own behavior.
    """
    original = [item("a", "extension", "Extension is 412.")]
    result = compare(original, [], [tombstone("a", "pruned")], {"a"})

    assert [c.verdict for c in result] == [DEGRADED]


# -- what the store recorded ----------------------------------------------


def test_a_lost_reading_carries_the_reason_the_store_recorded():
    """A count without reasons tells a reader nothing they can act on."""
    original = [item("a", "small_talk", "Mentioned the weather.")]
    result = compare(
        original, [], [tombstone("a", "no reuse value (reuse_value=none)")],
        set(),
    )

    assert result[0].reasons == ("no reuse value (reuse_value=none)",)


def test_a_reading_gone_with_no_tombstone_is_reported_as_unaccounted():
    """The check on the copy-on-write claim, run on real output.

    Every deletion appends a tombstone carrying its reason, so a disappearance
    with no record behind it should be impossible. Naming it is how that gets
    verified on each run instead of only in a test of the store.
    """
    original = [item("a", "address", "14 Oak Street")]
    result = compare(original, [], [], set())

    assert result[0].reasons == (UNACCOUNTED,)
    assert summarize(result)["unaccounted"] == 1


def test_the_reason_breakdown_groups_by_kind():
    """Which session superseded a reading belongs per item, not in summary."""
    original = [
        item("a", "one", "x"),
        item("b", "two", "y"),
        item("c", "three", "z"),
    ]
    result = compare(original, [], [
        tombstone("a", "no reuse value (reuse_value=none)"),
        tombstone("b", "superseded by s-2026-01-15-01"),
        tombstone("c", "superseded by s-2026-02-01-01"),
    ], set())

    assert summarize(result)["degraded_by_reason"] == {
        "no reuse value": 1,
        "superseded by a later session": 2,
    }


# -- the summary -----------------------------------------------------------


def test_the_verdicts_account_for_every_question_asked():
    """The four buckets are exhaustive, or a subject went missing silently."""
    original = [
        item("a", "kept", "x"),
        item("b", "merged", "y"),
        item("c", "merged", "z"),
        item("d", "gone", "w"),
        item("e", "tied", "p"),
        item("f", "tied", "q"),
    ]
    consolidated = [
        item("a", "kept", "x"),
        item("b", "merged", "y"),
        item("e", "tied", "p"),
        item("f", "tied", "q"),
    ]
    result = compare(
        original, consolidated,
        [tombstone("c", "merged into b"), tombstone("d", "no reuse value")],
        {"e", "f"},
    )
    counts = summarize(result)

    assert counts["queries"] == 4
    assert sum(counts["counts"].values()) == counts["queries"]
    assert counts["counts"] == {
        IMPROVED: 1, UNCHANGED: 1, DEFERRED: 1, DEGRADED: 1,
    }


def test_an_empty_run_summarizes_to_nothing_rather_than_failing():
    counts = summarize([])

    assert counts["queries"] == 0
    assert sum(counts["counts"].values()) == 0


# -- over the real fixture -------------------------------------------------


@pytest.fixture
def pilot(repo_root):
    """The comparison for pilot-100, taken from a real run."""
    from orchestrator.__main__ import build
    from orchestrator import RunConfig

    _store, orchestrator, _scorer = build(repo_root)
    log = orchestrator.run(RunConfig(fixture_ids=("pilot-100",)))
    return log.outcomes[0].comparison


def test_the_pilot_run_asks_one_question_per_planted_subject(pilot):
    """One hundred items, one hundred questions, derived from the store."""
    assert len(pilot) == 100


def test_the_pilot_run_improves_more_subjects_than_it_degrades(pilot):
    """The half of the result that says consolidation was worth doing.

    Improved at zero would mean consolidation cost something and returned
    nothing, and the honest conclusion would be to leave the history alone.
    """
    counts = summarize(pilot)["counts"]

    assert counts[IMPROVED] == 35
    assert counts[UNCHANGED] == 39
    assert counts[DEFERRED] == 4
    assert counts[DEGRADED] == 22
    assert counts[IMPROVED] > counts[DEGRADED]


def test_every_lost_answer_in_the_pilot_run_was_recorded(pilot):
    """NFR-04 on a hundred items: no disappearance without a tombstone."""
    assert summarize(pilot)["unaccounted"] == 0


def test_every_degraded_subject_in_the_pilot_run_was_pruned(pilot):
    """What consolidation cost the store, and on whose authority.

    All twenty-two were items the pruner marked as having no reuse value.
    Whether that judgment was right is what noise pruning measures; this says
    only that nothing else took an answer away.
    """
    assert summarize(pilot)["degraded_by_reason"] == {"no reuse value": 22}


def test_the_declined_subjects_are_the_four_sharing_a_timestamp(pilot):
    """Four deferred, matching the four contradictions the fixture tied."""
    deferred = [c for c in pilot if c.verdict == DEFERRED]

    assert len(deferred) == 4
    for comparison in deferred:
        assert len(comparison.before) == 2
        assert comparison.after == comparison.before
