# Consolidator tests (M5): the rulings reach the store in one copy-on-write run.
"""Consolidator tests (M5), guarding FR-03 to FR-07.

Black box. Claims go in, the store is read back, and the state of the copy is
compared with what the rules decided.

Where the rule tests check each branch in isolation, these check the
assembly: that three sets of rulings about the same claim resolve to one
action, that a claim no rule touched is still there afterwards, and that the
whole pass happens inside a single run. One consolidation is one run, because
a second begin_run overwrites the copy the first one produced.
"""

import json

import pytest

from consolidator import Consolidator
from pruner import Pruner
from store_adapter import MemoryStoreAdapter

# Test level: the subject is M5's contract with a real pruner and a real store (FR-14).
pytestmark = pytest.mark.integration

EARLY = "2026-09-02T10:14:00Z"
MIDDLE = "2026-09-15T15:02:00Z"
LATE = "2026-10-14T09:41:00Z"


@pytest.fixture
def adapter(tmp_path):
    return MemoryStoreAdapter(tmp_path / "store")


def live(adapter):
    """Subject to surviving text, which is what a later retrieval would see."""
    return {item["subject_key"]: item["text"] for item in adapter.items()}


def buried(adapter):
    """The ids this run tombstoned."""
    return {record["item_id"] for record in adapter.tombstones()}


@pytest.fixture
def one_of_each(claim):
    """A contradiction, a duplicate pair, a noise item and a must-keep item."""
    return [
        claim("s-1-00", canonical_value="delivery address is the home",
              value="Delivery address is the home.", session_timestamp=EARLY),
        claim("s-1-01", subject_key="small_talk", canonical_value="weather",
              value="Remarked that the weather was warm.", reuse_value="none",
              session_timestamp=EARLY),
        claim("s-2-00", subject_key="allergy", canonical_value="peanut allergy",
              value="Allergic to peanuts.", session_timestamp=MIDDLE),
        claim("s-2-01", subject_key="display_mode", canonical_value="dark mode",
              value="Prefers dark display mode.", reuse_value="low",
              session_timestamp=MIDDLE),
        claim("s-3-00", canonical_value="delivery address is the office",
              value="Delivery address is the office.", session_timestamp=LATE),
        claim("s-3-01", subject_key="display_mode", canonical_value="Dark Mode",
              value="Prefers a darker screen setting.", reuse_value="low",
              session_timestamp=LATE),
    ]


def test_one_run_resolves_every_class_at_once(adapter, one_of_each):
    """The expected end state for a fixture holding one of each planted class."""
    result = Consolidator(adapter, Pruner()).consolidate(one_of_each)

    assert live(adapter) == {
        "delivery_address": "Delivery address is the office.",
        "allergy": "Allergic to peanuts.",
        "display_mode": "Prefers dark display mode.",
    }
    assert buried(adapter) == {"s-1-00", "s-1-01", "s-3-01"}
    assert result["needs_review"] == []


def test_a_claim_no_rule_touched_survives(adapter, one_of_each):
    """A unique, reusable subject is neither merged nor superseded nor pruned.

    The default has to be keep. An implementation that wrote only what a
    ruling named would drop the allergy note, which is the one item the whole
    design exists to protect.
    """
    Consolidator(adapter, Pruner()).consolidate(one_of_each)

    assert live(adapter)["allergy"] == "Allergic to peanuts."
    assert "s-2-00" not in buried(adapter)


def test_a_tombstone_beats_a_keep_on_the_same_claim(adapter, claim):
    """Two rules disagreeing about one claim resolve to the reversible action.

    Premise: a duplicate pair whose reading is then superseded by a later
    session. The merge rules the earlier claim a survivor; the contradiction
    rules it superseded. Leaving that unordered would make the outcome depend
    on input order, so the recoverable action wins.
    """
    claims = [
        claim("s-1-00", canonical_value="the home", session_timestamp=EARLY),
        claim("s-2-00", canonical_value="the home", session_timestamp=MIDDLE),
        claim("s-3-00", canonical_value="the office", session_timestamp=LATE),
    ]
    Consolidator(adapter).consolidate(claims)

    assert buried(adapter) == {"s-1-00", "s-2-00"}
    assert live(adapter) == {"delivery_address": "the office"}


def test_a_subject_left_for_review_is_neither_written_nor_deleted(adapter, claim):
    """A declined subject keeps every reading and reports itself.

    Reporting beats guessing. A rule that picked one of two readings sharing
    a timestamp would publish a coin toss as a measurement.
    """
    claims = [
        claim("s-1-00", canonical_value="ends 4417", session_timestamp=EARLY),
        claim("s-2-00", canonical_value="ends 4471", session_timestamp=EARLY),
    ]
    result = Consolidator(adapter, Pruner()).consolidate(claims)

    assert (result["written"], result["tombstoned"]) == (0, 0)
    assert [decision.claim_id for decision in result["needs_review"]] == [
        "s-1-00",
        "s-2-00",
    ]
    assert len(adapter.items()) == 2


def test_a_merged_survivor_records_every_source_session(adapter, one_of_each):
    """Provenance in the copy holds the union the merge folded in (FR-07)."""
    Consolidator(adapter, Pruner()).consolidate(one_of_each)
    survivor = next(
        item for item in adapter.items() if item["subject_key"] == "display_mode"
    )

    assert survivor["merged_from"] == ["s-2", "s-3"]


def test_the_original_store_keeps_every_claim_the_run_buried(adapter, one_of_each):
    """Consolidation writes to a copy; the original still holds all six claims.

    This is the property that makes a bad run discardable rather than
    permanent, so it is asserted against the original log itself rather than
    inferred from the copy.
    """
    Consolidator(adapter, Pruner()).consolidate(one_of_each)
    original = (adapter.root / MemoryStoreAdapter.ORIGINAL).read_text(
        encoding="utf-8"
    )
    recorded = {json.loads(line)["item_id"] for line in original.splitlines()}

    assert recorded == {claim["claim_id"] for claim in one_of_each}


def test_the_pruner_is_optional(adapter, one_of_each):
    """Without a pruner the noise item survives, and nothing else changes.

    Pruning is the only stage that deletes on grounds of value rather than
    of a later statement, so it is the stage a run has to be able to omit.
    """
    Consolidator(adapter).consolidate(one_of_each)

    assert live(adapter)["small_talk"] == "Remarked that the weather was warm."
    assert buried(adapter) == {"s-1-00", "s-3-01"}
