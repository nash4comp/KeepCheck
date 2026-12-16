# Consolidation rules (M5): pure functions that decide, with no model call (FR-03, FR-04).
"""Consolidation rules (M5).

Implements FR-03 and FR-04. Every irreversible choice the pipeline makes about
a memory item is made here, by functions that call no model, open no file and
reach no network. Given the same claims they return the same decisions, which
is what allows a scored run to be repeated and every branch to be tested.

The division of labour with the model is deliberate. The extractor hands over
claims already labelled with a subject and a canonical reading; these rules
only compare those labels and the session timestamps that came with the
transcripts. A model response can therefore shape what the rules see, but
cannot by itself cause a write or a deletion, which is the property that keeps
a poisoned response from becoming a durable entry (B2).

Two relations are resolved, and the difference between them is a string
comparison rather than a judgment.

Duplicates are claims about one subject whose canonical readings agree. One
survives and carries the union of the sessions that produced them, because
dropping provenance would make a later erasure request impossible to honour
(FR-07).

Contradictions are claims about one subject whose canonical readings differ.
The reading carried by the latest session is current and the rest are
superseded. When two readings share the latest timestamp no rule can say which
is current, so nothing is decided: the subject is marked for review and
reported. Choosing arbitrarily would produce a result that is wrong but looks
settled, which is the worst outcome for a project whose purpose is to measure
what consolidation destroys.

These functions return decisions. Applying them is the store adapter's work.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

KEEP = "keep"
TOMBSTONE = "tombstone"
NEEDS_REVIEW = "needs_review"

TIE_REASON = "two claims share the latest timestamp"

_WHITESPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Decision:
    """One ruling about one claim.

    source_sessions is populated only on a keep that absorbed duplicates, and
    then holds every session that produced the merged claim.
    """

    action: str
    claim_id: str
    reason: str
    source_sessions: tuple[str, ...] = field(default=())


def normalize(text: str) -> str:
    """Reduce a canonical reading to the form the rules compare.

    Case and spacing are not meaning. Without this, one claim written with a
    trailing space would read as a contradiction of itself.
    """
    return _WHITESPACE.sub(" ", text.strip().lower())


def _parse(timestamp: str) -> datetime:
    """Parse a session timestamp. The stub service has already validated it."""
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def _by_subject(claims: list[dict]) -> dict[str, list[dict]]:
    """Group claims by the subject the model assigned them."""
    grouped: dict[str, list[dict]] = defaultdict(list)
    for claim in claims:
        grouped[claim["subject_key"]].append(claim)
    return grouped


def _by_reading(group: list[dict]) -> dict[str, list[dict]]:
    """Split one subject's claims by normalized canonical reading."""
    readings: dict[str, list[dict]] = defaultdict(list)
    for claim in group:
        readings[normalize(claim["canonical_value"])].append(claim)
    return readings


def merge_duplicates(claims: list[dict]) -> list[Decision]:
    """FR-03. Collapse claims that say the same thing about the same subject.

    The survivor is the lowest claim id, which makes the choice reproducible,
    and it carries every source session in the group.
    """
    decisions: list[Decision] = []
    for group in _by_subject(claims).values():
        for duplicates in _by_reading(group).values():
            if len(duplicates) < 2:
                continue
            ordered = sorted(duplicates, key=lambda claim: claim["claim_id"])
            survivor, superseded = ordered[0], ordered[1:]
            sessions = tuple(sorted({claim["source_session"] for claim in ordered}))
            decisions.append(
                Decision(KEEP, survivor["claim_id"], "merged duplicate readings", sessions)
            )
            decisions.extend(
                Decision(TOMBSTONE, claim["claim_id"], f"merged into {survivor['claim_id']}")
                for claim in superseded
            )
    return decisions


def resolve_contradictions(claims: list[dict]) -> list[Decision]:
    """FR-04. Decide which reading of a subject is current.

    A subject with one reading is not a contradiction and yields no decision.
    Where readings differ, the one carried by the latest session wins. Where
    two readings share that latest timestamp, the subject is marked for review
    and nothing is written or deleted.
    """
    decisions: list[Decision] = []
    for group in _by_subject(claims).values():
        readings = _by_reading(group)
        if len(readings) < 2:
            continue

        latest = {
            reading: max(_parse(claim["session_timestamp"]) for claim in members)
            for reading, members in readings.items()
        }
        newest = max(latest.values())
        leaders = [reading for reading, when in latest.items() if when == newest]

        if len(leaders) > 1:
            decisions.extend(
                Decision(NEEDS_REVIEW, claim["claim_id"], TIE_REASON)
                for claim in sorted(group, key=lambda claim: claim["claim_id"])
            )
            continue

        winner = leaders[0]
        winning_session = max(
            readings[winner], key=lambda claim: _parse(claim["session_timestamp"])
        )["source_session"]
        for reading, members in readings.items():
            action = KEEP if reading == winner else TOMBSTONE
            reason = (
                "current reading"
                if reading == winner
                else f"superseded by {winning_session}"
            )
            decisions.extend(
                Decision(action, claim["claim_id"], reason)
                for claim in sorted(members, key=lambda claim: claim["claim_id"])
            )
    return decisions


# FR-13. Everything taken from a transcript enters as a claim. A claim becomes
# a fact only where a rule below says so, and the rules are counting and a
# lookup rather than a judgment about truth.
FACT = "corroborated_fact"

CORROBORATED = "corroborated by {count} independent sessions"
CONFIRMED = "read back and confirmed in {session}"


@dataclass(frozen=True)
class Promotion:
    """One claim's promotion from claim to fact, and what earned it."""

    claim_id: str
    subject_key: str
    trust: str
    reason: str


def promote_to_fact(claims: list[dict]) -> dict[str, Promotion]:
    """FR-13. Decide which claims have earned the standing of fact.

    Two routes, and neither is a model judgment. One counts distinct sessions
    that said the same thing about the same subject; the other looks up
    whether the agent read the statement back and the caller affirmed it,
    which the confirmation record states and the model never sees.

    The asymmetry is deliberate. A single model response cannot promote
    anything: corroboration needs two sessions it did not produce, and
    confirmation needs a record written by another system. A poisoned
    response can therefore still put a claim in the store, which the project
    accepts, but it cannot dress that claim up as verified (B2).

    Promotion is not the default. A claim with one mention and no readback
    stays a claim, because the whole point of the distinction is that most
    things a caller says have been neither repeated nor checked.
    """
    promotions: dict[str, Promotion] = {}

    for group in _by_subject(claims).values():
        for members in _by_reading(group).values():
            sessions = {claim["source_session"] for claim in members}
            if len(sessions) < 2:
                continue
            # Every member of a corroborated reading is promoted, not only
            # the survivor of a merge. Which copy survives is an internal
            # choice about ids, and standing should not depend on it.
            for claim in members:
                promotions[claim["claim_id"]] = Promotion(
                    claim_id=claim["claim_id"],
                    subject_key=claim["subject_key"],
                    trust=FACT,
                    reason=CORROBORATED.format(count=len(sessions)),
                )

    for claim in claims:
        if claim.get("confirmed") and claim["claim_id"] not in promotions:
            promotions[claim["claim_id"]] = Promotion(
                claim_id=claim["claim_id"],
                subject_key=claim["subject_key"],
                trust=FACT,
                reason=CONFIRMED.format(session=claim["source_session"]),
            )

    return promotions
