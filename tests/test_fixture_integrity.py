# Checks that the measurement fixture is still the fixture the results assume.
"""Integrity tests for the pilot-100 fixture.

A fixture that drifts does not announce itself. Every figure in the results
section is a ratio whose denominator is a count in these files, so an item
added, dropped, or misfiled changes a published number silently and the suite
goes on passing. These tests fix the composition in place.

They also fix the four cases the measurement depends on. Those are the reason
the scores are not all one, and a regeneration that quietly made them easy
would leave a fixture that passes everything and measures nothing.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# Test level: the subject is the shipped test data the whole experiment rests on (FR-14).
pytestmark = pytest.mark.system

FIXTURE_ID = "pilot-100"
CONVENTIONAL = "conventional_transcription"
UNCONVENTIONAL = "unconventional_transcription"


@pytest.fixture
def transcript(repo_root) -> dict:
    path = Path(repo_root) / "fixtures" / "transcripts" / f"{FIXTURE_ID}.json"
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def labels(repo_root) -> dict:
    path = (
        Path(repo_root) / "fixtures" / "labels" / f"{FIXTURE_ID}.labels.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.fixture
def responses(repo_root) -> dict:
    path = (
        Path(repo_root) / "fixtures" / "model_responses"
        / f"{FIXTURE_ID}.responses.json"
    )
    return json.loads(path.read_text(encoding="utf-8"))


def planted_of(labels: dict, klass: str) -> list[dict]:
    return [label for label in labels["planted"] if label["class"] == klass]


# -- composition -----------------------------------------------------------


def test_the_fixture_plants_one_hundred_items(labels):
    """The denominator of every published ratio."""
    assert len(labels["planted"]) == 100


def test_the_classes_are_split_as_the_design_states(labels):
    """Twenty, twenty, thirty, thirty. A shift here moves every score."""
    counts = {
        klass: len(planted_of(labels, klass))
        for klass in ("contradiction", "duplicate", "noise", "must_keep")
    }
    assert counts == {
        "contradiction": 20,
        "duplicate": 20,
        "noise": 30,
        "must_keep": 30,
    }


def test_must_keep_is_split_evenly_between_the_strata(labels):
    """Fifteen each, or the loss comparison compares unequal groups.

    NFR-09 exists to show whether loss falls harder on callers whose speech
    transcribes least cleanly. Unequal strata would make a difference in the
    rates ambiguous between a real disparity and a sampling artifact.
    """
    strata: dict[str, int] = {}
    for label in planted_of(labels, "must_keep"):
        strata[label["stratum"]] = strata.get(label["stratum"], 0) + 1
    assert strata == {CONVENTIONAL: 15, UNCONVENTIONAL: 15}


def test_every_planted_item_has_a_distinct_subject(labels):
    """Labels join to stored items on subject_key, so a collision misscores."""
    subjects = [label["subject_key"] for label in labels["planted"]]
    assert len(set(subjects)) == len(subjects)


def test_the_stated_composition_matches_what_was_planted(labels):
    """The file's own summary is checked, not trusted."""
    counts = labels["composition"]
    assert counts["total"] == len(labels["planted"])
    assert counts["must_keep_by_stratum"] == {
        CONVENTIONAL: 15,
        UNCONVENTIONAL: 15,
    }


# -- the four hard cases ---------------------------------------------------


def test_exactly_four_contradictions_share_a_timestamp(labels, transcript):
    """The case where declining is correct and choosing is a coin toss."""
    tied = [
        label for label in planted_of(labels, "contradiction")
        if label["expected"] == "needs_review"
    ]
    assert len(tied) == 4

    stamps = {
        session["session_id"]: session["timestamp"]
        for session in transcript["sessions"]
    }
    for label in tied:
        first, second = label["sources"]
        assert stamps[first] == stamps[second]


def test_two_contradictions_cannot_be_settled_by_recency(labels):
    """The case the rule gets wrong, kept so H1 is tested rather than assumed.

    Without these every contradiction is settlable and the hypothesis passes
    without having been asked the question.
    """
    stale = [
        label for label in labels["planted"]
        if label.get("stale_restatement")
    ]
    assert len(stale) == 2
    for label in stale:
        assert label["expected_value"] != label["superseded_value"]


def test_eight_noise_items_read_as_worth_keeping(labels, responses):
    """The traps, and the classification that makes them traps.

    The item is planted as noise and classified as high reuse value, so the
    pruner never sees it. If a regeneration rated these none they would prune
    cleanly and noise pruning would read one, having measured nothing.
    """
    traps = [label for label in labels["planted"] if label.get("trap")]
    assert len(traps) == 8

    classified = {
        claim["subject_key"]: claim["reuse_value"]
        for claims in responses["sessions"].values()
        for claim in claims
    }
    for label in traps:
        assert classified[label["subject_key"]] == "high"


def test_six_near_pairs_split_one_fact_into_two_subjects(labels):
    """Wording that nearly matches, subjects that do not.

    Both members must survive. A system that merged on string similarity
    would collapse each pair and destroy one of the two facts.
    """
    pairs: dict[str, list[dict]] = {}
    for label in labels["planted"]:
        if "near_pair" in label:
            pairs.setdefault(label["near_pair"], []).append(label)

    assert len(pairs) == 6
    for members in pairs.values():
        assert len(members) == 2
        first, second = members
        assert first["subject_key"] != second["subject_key"]
        assert first["expected_value"] != second["expected_value"]
        assert {first["stratum"], second["stratum"]} == {
            CONVENTIONAL, UNCONVENTIONAL
        }


def test_six_must_keep_items_sit_one_notch_above_the_default_threshold(labels):
    """Where NFR-08 is measured: the items a stricter threshold destroys.

    All six are rated low reuse value, so the default run keeps them and the
    next setting up buries them. With none of these, raising the threshold
    would cost nothing and the trade-off would be unmeasurable.
    """
    at_risk = [
        label for label in planted_of(labels, "must_keep")
        if label.get("reuse_value") == "low"
    ]
    assert len(at_risk) == 6
    harder_hit = sum(
        1 for label in at_risk if label["stratum"] == UNCONVENTIONAL
    )
    assert harder_hit == 5


# -- the three files agree with each other ---------------------------------


def test_every_planted_subject_appears_in_the_transcript(labels, responses):
    """A label for an item nobody said would score against nothing."""
    classified = {
        claim["subject_key"]
        for claims in responses["sessions"].values()
        for claim in claims
    }
    for label in labels["planted"]:
        assert label["subject_key"] in classified


def test_every_cited_session_exists(labels, transcript):
    """A label's sources are read back in the report, so they must resolve."""
    sessions = {s["session_id"] for s in transcript["sessions"]}
    for label in labels["planted"]:
        for source in label["sources"]:
            assert source in sessions


def test_paired_items_span_two_sessions(labels):
    """A pair inside one session has no timestamps to compare.

    Contradiction resolution reads the session each reading came from, and a
    merge records the sessions it folded together. Both are meaningless when
    the pair sits in a single session.
    """
    for klass in ("contradiction", "duplicate"):
        for label in planted_of(labels, klass):
            assert len(set(label["sources"])) == 2


def test_the_transcript_and_the_responses_cover_the_same_sessions(
    transcript, responses
):
    """A session with no classification contributes no claims and no score."""
    assert {s["session_id"] for s in transcript["sessions"]} == set(
        responses["sessions"]
    )


def test_every_classified_claim_was_spoken_in_its_session(
    transcript, responses
):
    """The classification has to come from the turns, not from beside them."""
    spoken = {
        session["session_id"]: {turn["text"] for turn in session["turns"]}
        for session in transcript["sessions"]
    }
    for session_id, claims in responses["sessions"].items():
        for claim in claims:
            assert claim["value"] in spoken[session_id]


def test_the_labels_hold_ground_truth_the_responses_do_not(
    labels, responses
):
    """NFR-06, checked on the files rather than on the access guard.

    The pipeline identity may read the responses. If a class, a must-keep
    marking, or an expected value leaked into them, the pipeline could protect
    exactly the items it is scored on and the loss rate would fall for a
    reason that has nothing to do with consolidation working.
    """
    allowed = {"subject_key", "value", "canonical_value", "reuse_value"}
    for claims in responses["sessions"].values():
        for claim in claims:
            assert set(claim) == allowed

    ground_truth = {"class", "expected", "scored_by"}
    for label in labels["planted"]:
        assert ground_truth.issubset(label)
        # Only a must-keep item is filed by stratum; it is the only class the
        # loss comparison is drawn from.
        assert ("stratum" in label) == (label["class"] == "must_keep")


def test_the_composition_matches_the_architecture_document(labels, repo_root):
    """Traceability. The spec and the fixture must not be two copies.

    The counts above are pinned to literals, which is right for catching an
    edit to the fixture. It says nothing about the design document, and the
    pair can drift apart with both halves self-consistent: a fixture rebuilt
    to a new composition passes its own test while section 8 still states
    the old one, and the report cites a table nothing produced.

    So this reads the document and compares. It is the architecture that
    decides, and the fixture that has to agree with it.
    """
    import re

    spec = (repo_root / "docs" / "architecture.md").read_text(
        encoding="utf-8"
    )
    section = spec.split("## 8. Fixture composition", 1)[1]

    declared = {
        name.strip(): int(count)
        for name, count in re.findall(
            r"^\| ([A-Za-z][A-Za-z -]+?) +\| +(\d+) +\|", section, re.M
        )
    }
    assert declared, section[:400]

    rows = {
        "Contradiction pair": "contradiction",
        "Duplicate pair": "duplicate",
        "Noise": "noise",
        "Must-keep": "must_keep",
    }
    assert set(declared) == set(rows), declared

    for row, klass in rows.items():
        assert len(planted_of(labels, klass)) == declared[row], row
    assert sum(declared.values()) == len(labels["planted"])
