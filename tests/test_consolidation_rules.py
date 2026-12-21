# Consolidation rule tests (M5, white box): the branch for each ruling the rules can reach.
"""Consolidation rule tests (M5), guarding FR-03 and FR-04.

White box by design. These functions import no model, no network and no
filesystem, so every branch can be reached with a list of dictionaries and
checked against an expected ruling. That is the whole reason the judgment was
separated from the decision: a sampled model reply cannot be tested this way.

The tie case is tested first. A rule that picks a winner where no winner
exists reports a coin toss as a measurement, which is the one failure a loss
experiment cannot survive.
"""

import pytest

from consolidator import (
    KEEP,
    NEEDS_REVIEW,
    TIE_REASON,
    TOMBSTONE,
    merge_duplicates,
    normalize,
    resolve_contradictions,
)

# Test level: the subject is one module's rule functions, called with plain values (FR-14).
pytestmark = pytest.mark.unit

LATE = "2026-10-14T09:41:00Z"
EARLY = "2026-09-02T10:14:00Z"
HOME = "delivery address is the home"
OFFICE = "delivery address is the office"


def actions(decisions):
    """Map claim id to the action ruled on it, for comparison in one line."""
    return {decision.claim_id: decision.action for decision in decisions}


def test_a_timestamp_tie_is_left_for_review(claim):
    """Two readings sharing the latest timestamp yield needs_review, not a winner.

    Premise: one subject, two readings, identical session timestamps.
    Expected: every claim about the subject is marked for review, and the
    reason says why, so the report can explain the decline.
    """
    claims = [
        claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY),
        claim("s-2-00", canonical_value=OFFICE, session_timestamp=EARLY),
    ]
    decisions = resolve_contradictions(claims)

    assert actions(decisions) == {"s-1-00": NEEDS_REVIEW, "s-2-00": NEEDS_REVIEW}
    assert {decision.reason for decision in decisions} == {TIE_REASON}


def test_the_later_session_wins_a_contradiction(claim):
    """The reading carried by the latest session is current; the other is buried."""
    claims = [
        claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY),
        claim("s-2-00", canonical_value=OFFICE, session_timestamp=LATE),
    ]
    decisions = resolve_contradictions(claims)

    assert actions(decisions) == {"s-1-00": TOMBSTONE, "s-2-00": KEEP}
    buried = next(d for d in decisions if d.action == TOMBSTONE)
    assert buried.reason == "superseded by s-2"


def test_the_ruling_does_not_depend_on_input_order(claim):
    """The same two claims in the other order produce the same ruling.

    Order independence is the property that makes a run reproducible. Without
    it the score would move with however the sessions happened to be listed.
    """
    early = claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY)
    late = claim("s-2-00", canonical_value=OFFICE, session_timestamp=LATE)

    assert actions(resolve_contradictions([early, late])) == actions(
        resolve_contradictions([late, early])
    )


def test_a_zulu_timestamp_and_an_offset_compare_as_instants(claim):
    """The same instant written two ways is a tie, not an ordering.

    "2026-09-02T10:14:00Z" sorts after "2026-09-02T10:14:00+00:00" as text,
    so a string comparison would silently name a winner here. The rules parse
    instead, which is the difference between a tie and a wrong answer that
    looks right.
    """
    claims = [
        claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY),
        claim(
            "s-2-00",
            canonical_value=OFFICE,
            session_timestamp="2026-09-02T10:14:00+00:00",
        ),
    ]
    decisions = resolve_contradictions(claims)

    assert {decision.action for decision in decisions} == {NEEDS_REVIEW}


def test_a_subject_with_one_claim_yields_no_ruling(claim):
    """One claim about a subject is not a contradiction and not a duplicate."""
    claims = [claim("s-1-00", canonical_value=HOME)]

    assert resolve_contradictions(claims) == []
    assert merge_duplicates(claims) == []


def test_empty_input_yields_no_ruling():
    """No claims means no rulings, not an exception."""
    assert resolve_contradictions([]) == []
    assert merge_duplicates([]) == []


def test_one_reading_held_twice_is_a_duplicate_not_a_contradiction(claim):
    """Two claims that say the same thing are merged, and nothing is superseded.

    The distinction rests on canonical_value, which the model supplies. Where
    the readings agree the subject has no contradiction to resolve, however
    different the two surface wordings are.
    """
    claims = [
        claim("s-1-00", canonical_value=HOME, value="It goes to the house.",
              session_timestamp=EARLY),
        claim("s-2-00", canonical_value=HOME, value="Send it home.",
              session_timestamp=LATE),
    ]

    assert resolve_contradictions(claims) == []
    assert actions(merge_duplicates(claims)) == {"s-1-00": KEEP, "s-2-00": TOMBSTONE}


def test_the_merge_survivor_is_the_lowest_claim_id(claim):
    """Which duplicate survives is fixed by id, so the choice is reproducible."""
    claims = [
        claim("s-2-00", canonical_value=HOME, session_timestamp=LATE),
        claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY),
    ]
    survivor = next(d for d in merge_duplicates(claims) if d.action == KEEP)

    assert survivor.claim_id == "s-1-00"


def test_a_merged_survivor_carries_every_source_session(claim):
    """The survivor holds the union of sessions, so no call loses its trace.

    Provenance is what keeps an erasure request answerable after
    consolidation (FR-07). A merge that kept only the survivor's own session
    would quietly make one caller's record unfindable.
    """
    claims = [
        claim("s-2-00", canonical_value=HOME),
        claim("s-1-00", canonical_value=HOME),
    ]
    survivor = next(d for d in merge_duplicates(claims) if d.action == KEEP)

    assert survivor.source_sessions == ("s-1", "s-2")


def test_two_subjects_are_ruled_on_independently(claim):
    """A contradiction in one subject leaves another subject alone."""
    claims = [
        claim("s-1-00", canonical_value=HOME, session_timestamp=EARLY),
        claim("s-2-00", canonical_value=OFFICE, session_timestamp=LATE),
        claim("s-2-01", subject_key="allergy", canonical_value="allergic to peanuts",
              session_timestamp=LATE),
    ]

    assert "s-2-01" not in actions(resolve_contradictions(claims))


def test_normalize_ignores_case_and_spacing():
    """Readings that differ only in case or whitespace are one reading.

    Without this a claim written with a trailing space would read as a
    contradiction of itself, and the rules would bury a statement in favor of
    the same statement.
    """
    assert normalize("  Dark   Display Mode ") == "dark display mode"
    assert normalize("dark display mode") == normalize("DARK DISPLAY MODE")
