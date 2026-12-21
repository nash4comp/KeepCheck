# Pruner tests (M6): deletion is a recoverable tombstone, and the threshold is measurable.
"""Pruner tests (M6), guarding FR-05, FR-06 and NFR-08.

Black box. The pruner is handed claims and its rulings are read back.

It returns rulings and writes nothing, which is why these tests need no
store. That shape was not the first design: a pruner holding the store had to
open its own copy-on-write run, and a second run overwrites the first. One
consolidation is one run.

The threshold is a constructor argument because what pruning destroys is the
quantity this project exists to measure (NFR-08), not a setting to get right
once.
"""

import pytest

from consolidator import TOMBSTONE, Consolidator
from pruner import DEFAULT_THRESHOLD, REUSE_ORDER, Pruner
from store_adapter import MemoryStoreAdapter

# Test level: the subject is M6's ruling function; a store appears only to show a tombstone is recoverable (FR-14).
pytestmark = pytest.mark.unit


def ruled(claims, threshold=DEFAULT_THRESHOLD):
    """The set of claim ids this threshold marks for deletion."""
    return {decision.claim_id for decision in Pruner(threshold).prune(claims)}


@pytest.fixture
def mixed(claim):
    """One claim at each reuse level, so a threshold has something to cut."""
    return [
        claim("s-1-00", subject_key="small_talk", canonical_value="weather",
              reuse_value="none"),
        claim("s-1-01", subject_key="display_mode", canonical_value="dark mode",
              reuse_value="low"),
        claim("s-1-02", subject_key="allergy", canonical_value="peanut allergy",
              reuse_value="high"),
    ]


def test_a_claim_with_no_reuse_value_is_marked_for_deletion(mixed):
    """The default threshold removes noise and nothing else."""
    assert ruled(mixed) == {"s-1-00"}


def test_the_default_threshold_leaves_a_must_keep_claim_alone(mixed):
    """An allergy note is not pruned at the default setting."""
    assert "s-1-02" not in ruled(mixed)
    assert DEFAULT_THRESHOLD == "none"


def test_raising_the_threshold_removes_more(mixed):
    """Each level is a superset of the one below it, as REUSE_ORDER implies."""
    assert ruled(mixed, "none") == {"s-1-00"}
    assert ruled(mixed, "low") == {"s-1-00", "s-1-01"}
    assert ruled(mixed, "high") == {"s-1-00", "s-1-01", "s-1-02"}


def test_the_highest_threshold_destroys_a_must_keep_claim(mixed):
    """At threshold "high" the allergy note is marked for deletion.

    This is not a bug to fix. It is the measurement: the configuration that
    prunes hardest is the one that destroys what a caller cannot afford to
    lose, and the scorer fails such a run rather than scoring it well
    (NFR-08). The test records the behavior so a later change to the ordering
    cannot hide it.
    """
    assert "s-1-02" in ruled(mixed, "high")


def test_an_unknown_threshold_is_refused_at_construction():
    """A misspelled level fails where it is given, not at the first prune."""
    with pytest.raises(ValueError) as refusal:
        Pruner("medium")

    assert "medium" in str(refusal.value)
    assert all(level in str(refusal.value) for level in REUSE_ORDER)


def test_pruning_is_pure(mixed):
    """Two prunes of the same claims agree, and the claims are not altered."""
    before = [dict(claim) for claim in mixed]
    pruner = Pruner()

    assert pruner.prune(mixed) == pruner.prune(mixed)
    assert mixed == before


def test_every_ruling_is_a_tombstone_and_names_the_reuse_level(mixed):
    """The reason carries the level that caused it, so a run is auditable."""
    rulings = Pruner("low").prune(mixed)

    assert {decision.action for decision in rulings} == {TOMBSTONE}
    assert sorted(decision.reason for decision in rulings) == [
        "no reuse value (reuse_value=low)",
        "no reuse value (reuse_value=none)",
    ]


def test_a_pruned_item_is_still_on_disk(tmp_path, mixed):
    """Deletion is a tombstone, so the record remains and the run is reversible.

    The strongest safety claim in the design is that a bad consolidation can
    be discarded. It holds only while a deleted item is still physically
    present, which is what include_deleted reads.
    """
    adapter = MemoryStoreAdapter(tmp_path / "store")
    Consolidator(adapter, Pruner()).consolidate(mixed)

    assert "s-1-00" not in {item["item_id"] for item in adapter.items()}
    assert "s-1-00" in {
        item["item_id"] for item in adapter.items(include_deleted=True)
    }
