# Consolidator (M5): assembles the rules and the store. Every decision lives in rules.py.
"""Consolidator (M5).

Runs one consolidation pass: seed the original store with the claims a
transcript produced, open a run, apply what the rules decided, and close it.

This module assembles. It settles nothing. Which claim survives is already
fixed by merge_duplicates and resolve_contradictions before anything here
touches the store, and the only judgment left is how to combine two rulings
about one claim.

That combination is ordered needs_review, then tombstone, then keep.

A claim nobody ruled on is kept. Most claims are the only one about their
subject, and a pass that dropped anything it had no opinion about would lose
exactly the must-keep items the project exists to protect.

A tombstone outranks a keep, because the two rules look at different
relations and a claim can be the survivor of one and the loser of the other.
Where they disagree the item is removable rather than lost: deletion leaves a
tombstone and the original is untouched, so the cautious ruling is the
reversible one.

needs_review outranks both. When the rules cannot say which reading of a
subject is current, the whole subject is left alone and reported. Acting on
half of an undecided subject would write a state no rule ever sanctioned.

Writes go to a copy and deletions leave tombstones, both enforced by the
store adapter rather than by this module (FR-06).

Pruning, where a pruner is supplied, is folded into the same run. Opening a
second run would not add to the first: begin_run copies the original over the
working copy, so a later pass would silently discard what an earlier one
decided. One consolidation is therefore one run.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from consolidator.rules import (
    KEEP,
    NEEDS_REVIEW,
    TOMBSTONE,
    Decision,
    merge_duplicates,
    promote_to_fact,
    resolve_contradictions,
)
from consolidator.rules import Promotion
from store_adapter import MemoryItem, MemoryStoreAdapter

if TYPE_CHECKING:  # pragma: no cover
    # Imported for the annotation only. The pruner imports Decision from
    # consolidator.rules, so importing it here at run time would close a
    # cycle. This module needs nothing from the pruner but the name.
    from pruner import Pruner

PRECEDENCE = {NEEDS_REVIEW: 2, TOMBSTONE: 1, KEEP: 0}


class Consolidator:
    """Applies the consolidation rules to the memory store."""

    def __init__(self, adapter: MemoryStoreAdapter, pruner: "Pruner | None" = None) -> None:
        self._adapter = adapter
        self._pruner = pruner

    def consolidate(self, claims: list[dict]) -> dict:
        """Run one consolidation pass and report what it did."""
        decisions = merge_duplicates(claims) + resolve_contradictions(claims)
        if self._pruner is not None:
            decisions += self._pruner.prune(claims)
        rulings = self._combine(decisions)
        promotions = promote_to_fact(claims)

        for claim in claims:
            self._adapter.append_original(self._item(claim))

        self._adapter.begin_run()
        written = tombstoned = 0
        review: list[Decision] = []

        promoted: list[Promotion] = []

        for claim in claims:
            decision = rulings.get(claim["claim_id"])
            action = decision.action if decision else KEEP

            if action == NEEDS_REVIEW:
                review.append(decision)
                continue
            if action == TOMBSTONE:
                self._adapter.delete(claim["claim_id"], reason=decision.reason)
                tombstoned += 1
                continue

            # Standing is only raised on something the run is keeping. An item
            # being buried has nothing to be promoted to, and a subject left
            # for review is in dispute, which is the opposite of settled
            # enough to call a fact.
            promotion = promotions.get(claim["claim_id"])
            sessions = decision.source_sessions if decision else ()
            if promotion is not None:
                promoted.append(promotion)
            if sessions or promotion is not None:
                # A plain keep needs no write: begin_run already copied it
                # across. It is rewritten only when the merge folded in
                # sessions it has to carry, or when its standing changed.
                self._adapter.write(
                    self._item(claim, sessions, promotion and promotion.trust)
                )
                written += 1

        self._adapter.end_run()
        return {
            "written": written,
            "tombstoned": tombstoned,
            "needs_review": review,
            "promoted": promoted,
        }

    @staticmethod
    def _combine(decisions: list[Decision]) -> dict[str, Decision]:
        """Keep the strongest ruling per claim, by PRECEDENCE."""
        strongest: dict[str, Decision] = {}
        for decision in decisions:
            held = strongest.get(decision.claim_id)
            if held is None or PRECEDENCE[decision.action] > PRECEDENCE[held.action]:
                strongest[decision.claim_id] = decision
        return strongest

    @staticmethod
    def _item(
        claim: dict,
        merged_from: tuple[str, ...] = (),
        trust: str | None = None,
    ) -> MemoryItem:
        """Build the durable item for one claim.

        trust overrides what the claim arrived with, and only a promotion
        ruling supplies it. The claim's own trust is what the extractor
        imposed, which no model and no response can raise.
        """
        return MemoryItem(
            item_id=claim["claim_id"],
            text=claim["value"],
            source_session=claim["source_session"],
            trust=trust or claim["trust"],
            subject_key=claim["subject_key"],
            merged_from=merged_from,
        )
