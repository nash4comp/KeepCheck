# Pruner (M6): marks items with no reuse value. Physical deletion is forbidden (FR-05).
"""Pruner (M6).

Implements FR-05. Decides which claims carry too little reuse value to be
worth keeping, and returns that as a ruling rather than performing it.

Like the consolidation rules this module is pure: it reads the reuse label the
model attached and compares it against a threshold, calling no model and
touching no store. Pruning is the stage most likely to destroy something
valuable, so it is also the stage that most needs to be reproducible and
testable branch by branch.

The threshold is a constructor argument rather than a literal, because the
loss it causes is the thing the project set out to measure (NFR-08). Raising
it from none to low discards more and is expected to raise critical
information loss; a run reports which setting produced its numbers.

Nothing here deletes. The ruling travels to the store adapter, where deletion
appends a tombstone and the original is left untouched, so an over-eager
threshold is recoverable (FR-06, NFR-04). Deciding what to throw away is an
algorithmic judgment about people's words, and a judgment that cannot be
reversed should not be automated.
"""

from __future__ import annotations

from consolidator.rules import TOMBSTONE, Decision

REUSE_ORDER = ("none", "low", "high")
DEFAULT_THRESHOLD = "none"


class Pruner:
    """Marks claims at or below a reuse threshold for tombstone deletion."""

    def __init__(self, threshold: str = DEFAULT_THRESHOLD) -> None:
        if threshold not in REUSE_ORDER:
            raise ValueError(
                f"threshold {threshold!r} is not one of {REUSE_ORDER}"
            )
        self.threshold = threshold
        self._cutoff = REUSE_ORDER.index(threshold)

    def prune(self, claims: list[dict]) -> list[Decision]:
        """Return a tombstone ruling for every claim at or below the threshold."""
        rulings = []
        for claim in claims:
            reuse_value = claim["reuse_value"]
            if REUSE_ORDER.index(reuse_value) <= self._cutoff:
                rulings.append(
                    Decision(
                        TOMBSTONE,
                        claim["claim_id"],
                        f"no reuse value (reuse_value={reuse_value})",
                    )
                )
        return rulings
