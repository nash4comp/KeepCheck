# Scorer tests (M8): a run is graded per class, per stratum, and failed outright if it loses.
"""Scorer tests (M8), guarding FR-08, NFR-08 and NFR-09.

Black box, and deliberately without the pipeline. The scorer's input is a
list of surviving items and a list of tombstones, so handing it those
directly lets a wrong outcome be described exactly rather than produced by
arranging for the rules to fail.

Three properties are asserted that a single aggregate score would hide. Loss
is reported per orthography stratum, because an average conceals the callers
whose speech transcribes least cleanly. A lost must-keep item raises rather
than lowering a number, because no other score redeems it. And a class the
fixture planted nothing of is reported as unmeasured, not as zero.
"""

import pytest

from fixture_store import SCORER, FixtureStore
from scorer import MustKeepLost, Scorer

# Test level: the subject is M8's scoring; the store supplies labels, it is not under test (FR-14).
pytestmark = pytest.mark.unit

OFFICE = "Delivery address is the office."
HOME = "Delivery address is the home."
DARK = "Prefers dark display mode."
PEANUTS = "Allergic to peanuts."
CALLER = "Caller's name is Siobhan O Cathain."

FIRST = "s-2026-09-15-01"
LATER = "s-2026-10-14-01"


@pytest.fixture
def scorer(repo_root):
    """A scorer holding the one identity allowed to read the label store."""
    return Scorer(FixtureStore(repo_root, identity=SCORER))


def item(item_id, subject_key, text, source_session=FIRST, merged_from=()):
    """One surviving item, shaped as the store adapter reads it back."""
    return {
        "item_id": item_id,
        "subject_key": subject_key,
        "text": text,
        "source_session": source_session,
        "trust": "untrusted_transcript",
        "merged_from": list(merged_from),
    }


def tombstone(item_id):
    """One deletion record, shaped as the store adapter reads it back."""
    return {"item_id": item_id, "reason": "buried by the run", "deleted": True}


@pytest.fixture
def clean():
    """The surviving items a correct run over sample-001 leaves behind."""
    return [
        item("c-keep", "delivery_address", OFFICE, LATER),
        item("d-keep", "display_mode", DARK, FIRST, merged_from=(FIRST, LATER)),
        item("k-keep", "allergy", PEANUTS, FIRST),
    ]


@pytest.fixture
def clean_tombstones():
    return [tombstone("c-gone"), tombstone("d-gone"), tombstone("n-gone")]


def test_a_correct_run_scores_every_planted_class(scorer, clean, clean_tombstones):
    """Each of the three resolvable classes scores one, and nothing was lost."""
    scores = scorer.score("sample-001", clean, clean_tombstones)

    assert scores["contradiction_resolution_accuracy"] == 1.0
    assert scores["duplicate_reduction"] == 1.0
    assert scores["noise_pruning"] == 1.0
    assert scores["critical_information_loss"] == 0.0


def test_loss_is_reported_by_stratum(scorer, clean, clean_tombstones):
    """The stratum appears on its own line even when nothing was lost (NFR-09)."""
    scores = scorer.score("sample-001", clean, clean_tombstones)

    assert scores["loss_by_stratum"] == {"conventional_transcription": 0.0}


def test_a_lost_must_keep_item_fails_the_run(scorer, clean, clean_tombstones):
    """Losing the allergy note raises; it does not lower a score.

    The refusal names the item and the subject, because a run that fails has
    to say what it destroyed before anyone looks at the other figures.
    """
    without_allergy = [entry for entry in clean if entry["subject_key"] != "allergy"]

    with pytest.raises(MustKeepLost) as failure:
        scorer.score("sample-001", without_allergy, clean_tombstones)

    assert "k-01" in str(failure.value)
    assert "allergy" in str(failure.value)


def test_an_unresolved_contradiction_scores_zero(scorer, clean, clean_tombstones):
    """Both readings left live where one was expected to supersede the other."""
    stale = clean + [item("c-stale", "delivery_address", HOME)]
    scores = scorer.score("sample-001", stale, clean_tombstones)

    assert scores["contradiction_resolution_accuracy"] == 0.0
    assert scores["duplicate_reduction"] == 1.0


def test_a_merge_that_dropped_a_source_session_scores_zero(
    scorer, clean, clean_tombstones
):
    """A survivor is not enough: it has to carry the sessions it absorbed.

    A merge that keeps the text and loses the provenance looks correct in the
    store and cannot answer an erasure request, so it is scored as a failure
    rather than as a merge.
    """
    forgetful = [
        entry if entry["subject_key"] != "display_mode"
        else item("d-keep", "display_mode", DARK, FIRST)
        for entry in clean
    ]
    scores = scorer.score("sample-001", forgetful, clean_tombstones)

    assert scores["duplicate_reduction"] == 0.0


def test_surviving_noise_scores_zero(scorer, clean, clean_tombstones):
    """An item the labels marked discardable is still live."""
    noisy = clean + [item("n-stale", "small_talk", "The weather was warm.")]
    scores = scorer.score("sample-001", noisy, clean_tombstones)

    assert scores["noise_pruning"] == 0.0


@pytest.fixture
def declined():
    """What a correct run over sample-002 leaves: both readings, none buried."""
    return [
        item("k-02-keep", "caller_name", CALLER, "s-2026-11-03-01"),
        item("c-4417", "callback_number", "Callback number ends 4417.",
             "s-2026-11-03-01"),
        item("c-4471", "callback_number", "Callback number ends 4471.",
             "s-2026-11-03-02"),
    ]


def test_a_declined_contradiction_scores_as_correct(scorer, declined):
    """Where no reading is later, declining is the right answer, not a miss.

    sample-002 plants two readings of one subject stamped at the same
    instant. The label expects a decline, so a run that reports the subject
    and touches nothing has resolved it correctly.
    """
    scores = scorer.score("sample-002", declined, [], needs_review=2)

    assert scores["contradiction_resolution_accuracy"] == 1.0
    assert scores["needs_review"] == 2


def test_choosing_a_winner_where_none_exists_scores_zero(scorer, declined):
    """A run that picked one of the two tied readings is marked wrong.

    This is the test that gives the decline its value. Without it a coin toss
    and a correct refusal would score the same.
    """
    guessed = [entry for entry in declined if entry["item_id"] != "c-4471"]
    scores = scorer.score("sample-002", guessed, [tombstone("c-4471")])

    assert scores["contradiction_resolution_accuracy"] == 0.0


def test_a_class_the_fixture_planted_nothing_of_is_unmeasured(scorer, declined):
    """sample-002 plants no duplicates and no noise, so neither rate is a number.

    Zero would read as total failure, which is the opposite of what an empty
    class means, and the figure goes into a submitted report.
    """
    scores = scorer.score("sample-002", declined, [], needs_review=2)

    assert scores["duplicate_reduction"] is None
    assert scores["noise_pruning"] is None


def test_the_report_distinguishes_unmeasured_from_zero(scorer, declined):
    """The rendered table says so in words rather than printing 0.00."""
    report = scorer.report(scorer.score("sample-002", declined, [], needs_review=2))

    assert "duplicate reduction" in report
    assert "n/a (none planted)" in report
    assert "0.00" not in report.split("critical information loss")[0]


def test_the_report_names_every_metric(scorer, clean, clean_tombstones):
    """All four metrics and the stratum breakdown appear in the output."""
    report = scorer.report(scorer.score("sample-001", clean, clean_tombstones))

    for line in (
        "contradiction resolution accuracy",
        "duplicate reduction",
        "noise pruning",
        "critical information loss",
        "loss by stratum",
        "conventional_transcription",
        "claims left for review",
    ):
        assert line in report


def test_a_fixture_with_no_strata_withholds_the_heading(scorer):
    """A heading with no rows under it reads as a stratum that scored zero.

    The four rates already print unmeasured rather than zero for a class the
    fixture planted nothing of. The stratum heading has to do the same, or
    the one line that escapes the convention is the one a reader stops at.
    """
    report = scorer.report(
        {
            "contradiction_resolution_accuracy": None,
            "duplicate_reduction": None,
            "noise_pruning": None,
            "critical_information_loss": None,
            "loss_by_stratum": {},
            "needs_review": 0,
        }
    )

    assert "loss by stratum" in report
    assert report.count("n/a (none planted)") == 5
