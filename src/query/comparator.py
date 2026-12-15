# Query layer: asks both stores the same question and classifies the answers.
"""Query comparison (FR-10).

Everything else here measures what consolidation destroyed. This measures what
it gained, which is the other half of the question and the half that decides
whether consolidating is worth doing at all. Without it the results section
can only show cost and loss, and the honest conclusion from cost and loss
alone is to leave the transcript history where it is.

The question is deliberately the one a caller-facing agent would ask: given a
subject, what does the store say about it now? Both stores are asked, the
original exactly as it stood before the run and the consolidated copy after,
and the pair of answers is classified.

Four verdicts, and keeping them apart is the point.

  improved    the original held several readings of one subject and the
              consolidated copy holds one, so an agent that used to receive a
              set to reconcile now receives an answer
  unchanged   both stores say the same thing
  deferred    the consolidated copy still holds several readings because the
              run declined to choose between them and said so
  degraded    the consolidated copy can no longer answer at all

Collapsing deferred into degraded would be the easy mistake. Declining to
settle a subject whose readings share a timestamp is the behavior this project
argues for, and counting it as an unanswerable subject would delete that
distinction from the results the moment it was measured.

Degraded is reported with the reason the store recorded for each disappearance
rather than as a bare count. Pruning an item with no reuse value removes an
answer on purpose; an answer that vanished with nothing written down is a
different event, and the two must not share one number. Every deletion in the
consolidated copy is a tombstone carrying its reason (FR-06, NFR-04), so this
distinction comes from the store's own audit trail and not from the labels.

No ground truth is read here. The subjects queried are derived from the
original store, so the comparison needs no label access and cannot be accused
of having chosen its questions once the answers were known.
"""

from __future__ import annotations

from dataclasses import dataclass, field

IMPROVED = "improved"
UNCHANGED = "unchanged"
DEFERRED = "deferred"
DEGRADED = "degraded"

VERDICTS = (IMPROVED, UNCHANGED, DEFERRED, DEGRADED)

UNACCOUNTED = "no record of the deletion"


@dataclass(frozen=True)
class SubjectComparison:
    """What both stores say about one subject, and what that amounts to."""

    subject_key: str
    before: tuple[str, ...]
    after: tuple[str, ...]
    verdict: str
    # Set on a degraded subject only: what the store recorded about each
    # reading that is no longer there.
    reasons: tuple[str, ...] = field(default=())

    @property
    def lost(self) -> tuple[str, ...]:
        """The readings the consolidated copy can no longer return."""
        return tuple(text for text in self.before if text not in self.after)


def subjects(items: list[dict]) -> tuple[str, ...]:
    """Every subject the store holds a reading for, in a stable order."""
    found = {item.get("subject_key", "") for item in items}
    return tuple(sorted(found - {""}))


def answer(items: list[dict], subject_key: str) -> tuple[str, ...]:
    """What one store returns when asked about one subject.

    Distinct readings, sorted, because an agent receiving two phrasings of one
    fact is receiving one answer stated twice and the order it arrives in is
    not information.
    """
    return tuple(sorted({
        item["text"] for item in items
        if item.get("subject_key") == subject_key
    }))


def compare(
    original: list[dict],
    consolidated: list[dict],
    tombstones: list[dict],
    declined: set[str],
) -> list[SubjectComparison]:
    """Put the same question to both stores, subject by subject.

    declined holds the claim ids the run marked for review. It is read from
    the run's own rulings rather than inferred from the stores, because a
    subject left with several readings on purpose and one left with several
    readings by accident look identical from the outside.
    """
    reasons = {
        record["item_id"]: record.get("reason", UNACCOUNTED)
        for record in tombstones
    }
    by_subject: dict[str, list[dict]] = {}
    for item in original:
        by_subject.setdefault(item.get("subject_key", ""), []).append(item)

    declined_subjects = {
        item.get("subject_key", "") for item in original
        if item["item_id"] in declined
    }

    results = []
    for subject in subjects(original):
        before = answer(original, subject)
        after = answer(consolidated, subject)
        results.append(SubjectComparison(
            subject_key=subject,
            before=before,
            after=after,
            verdict=_verdict(subject, before, after, declined_subjects),
            reasons=_reasons(by_subject[subject], after, reasons),
        ))
    return results


def _verdict(
    subject: str,
    before: tuple[str, ...],
    after: tuple[str, ...],
    declined_subjects: set[str],
) -> str:
    """Classify one subject's pair of answers.

    Order matters. An unanswerable subject is unanswerable whatever the run
    intended, so that is tested first; a declined subject is checked before
    the answers are compared, because declining leaves the readings alone and
    would otherwise read as unchanged.
    """
    if before and not after:
        return DEGRADED
    if subject in declined_subjects:
        return DEFERRED
    if before == after:
        return UNCHANGED
    if len(after) < len(before):
        return IMPROVED
    # Nothing in the pipeline adds a reading, so this is unreachable while the
    # rules only keep, merge, and bury. It is spelled out rather than left to
    # fall through, because a silent miscount here would be invisible.
    return UNCHANGED


def _reasons(
    items: list[dict], after: tuple[str, ...], recorded: dict[str, str]
) -> tuple[str, ...]:
    """What the store recorded about each reading that is gone.

    A reading with no tombstone behind it is reported as unaccounted for,
    which should never happen: copy-on-write with tombstone deletion means
    every disappearance leaves a record. Reporting it is how that claim gets
    checked on real output rather than only in a test.
    """
    return tuple(
        recorded.get(item["item_id"], UNACCOUNTED)
        for item in items
        if item["text"] not in after
    )


def summarize(comparisons: list[SubjectComparison]) -> dict:
    """Count the verdicts, and break the degraded ones down by reason."""
    counts = {verdict: 0 for verdict in VERDICTS}
    for comparison in comparisons:
        counts[comparison.verdict] += 1

    by_reason: dict[str, int] = {}
    for comparison in comparisons:
        if comparison.verdict != DEGRADED:
            continue
        for reason in comparison.reasons:
            by_reason[_family(reason)] = by_reason.get(_family(reason), 0) + 1

    return {
        "queries": len(comparisons),
        "counts": counts,
        "degraded_by_reason": dict(sorted(by_reason.items())),
        "unaccounted": by_reason.get(UNACCOUNTED, 0),
    }


def _family(reason: str) -> str:
    """Group a tombstone reason so the breakdown reads as a few kinds.

    The reasons carry specifics a reader needs per item and does not want in a
    summary: which session superseded a reading, for instance. The leading
    phrase is the kind.

    A merge is not among the kinds, because a merge always keeps a survivor
    and so never leaves a subject unanswerable. An unrecognized reason is
    returned whole rather than grouped: if one appears here, the specific
    wording is what a reader needs to see.
    """
    if reason.startswith("no reuse value"):
        return "no reuse value"
    if reason.startswith("superseded by"):
        return "superseded by a later session"
    return reason
