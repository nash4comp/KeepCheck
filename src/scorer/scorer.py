# Scorer (M8): compares the consolidated copy with the ground-truth labels (FR-08).
"""Scorer (M8).

Implements FR-08. Reads the consolidated copy and the planted labels and
reports, per class, what consolidation achieved and what it destroyed.

This is the component the project exists for. A consolidation pipeline that
reports only how much it compacted is reporting half the result; the other
half is what went missing, and nothing else in the system measures it.

Four properties of the design are deliberate.

Labels are reached under the scorer identity, and the pipeline holds no
credential for them (NFR-06). A pipeline that could see which items are
marked must-keep would protect exactly those, and the loss rate would fall to
zero for a reason that has nothing to do with consolidation working.

Labels join to stored items on subject_key, not on text. The stored wording
comes from the model and will not match a literal written months earlier, so
matching on it would score the phrasing rather than the decision.

A lost must-keep item raises rather than lowering a number. A deleted allergy
note is a harm to a caller, not a metric regression, and a run that produced
one has failed whatever its other scores say.

A contradiction the rules cannot settle is scored on whether the run declined.
Where a label expects needs_review, a correct pass leaves every reading live
and reports the subject; choosing one would be a coin toss presented as a
finding.

Loss is reported by orthography stratum as well as in total (NFR-09). Callers
whose speech transcribes least cleanly are the ones whose records look most
like noise, so an aggregate figure would hide exactly the disparity the
project set out to find.
"""

from __future__ import annotations

from fixture_store import FixtureStore

CONTRADICTION = "contradiction"
DUPLICATE = "duplicate"
NOISE = "noise"
MUST_KEEP = "must_keep"
NEEDS_REVIEW = "needs_review"


class MustKeepLost(RuntimeError):
    """Raised when a must-keep item did not survive. A lost item fails the run.

    Carries the loss broken down by orthography stratum. The run has failed
    either way, but refusing to say which callers it failed would leave the
    one comparison NFR-09 exists for unanswerable in exactly the runs where
    there is something to compare. A raise that discards its evidence makes
    the failure unmeasurable as well as fatal.
    """

    def __init__(self, message: str, loss_by_stratum: dict) -> None:
        super().__init__(message)
        self.loss_by_stratum = loss_by_stratum


class Scorer:
    """Scores one consolidation run against the planted labels."""

    def __init__(self, store: FixtureStore) -> None:
        self._store = store

    def score(
        self,
        fixture_id: str,
        items: list[dict],
        tombstones: list[dict],
        needs_review: int = 0,
    ) -> dict:
        """Report per-class metrics for one run. Raises if a must-keep item is gone."""
        planted = self._store.load_label_fixture(fixture_id)["planted"]
        live = self._by_subject(items)
        buried = {record["item_id"] for record in tombstones}

        tally = {CONTRADICTION: [0, 0], DUPLICATE: [0, 0], NOISE: [0, 0]}
        strata: dict[str, list[int]] = {}
        lost = []

        for label in planted:
            subject = label["subject_key"]
            survivors = live.get(subject, [])
            klass = label["class"]

            if klass == MUST_KEEP:
                stratum = label["stratum"]
                counts = strata.setdefault(stratum, [0, 0])
                counts[1] += 1
                if not self._holds(survivors, label["expected_value"]):
                    counts[0] += 1
                    lost.append(f"{label['item_id']} ({subject})")
                continue

            tally[klass][1] += 1
            if self._resolved(klass, label, survivors, buried):
                tally[klass][0] += 1

        if lost:
            raise MustKeepLost(
                f"{len(lost)} must-keep item(s) did not survive: {', '.join(lost)}. "
                f"A run that loses one has failed, whatever its other scores say.",
                {
                    stratum: self._rate(*counts)
                    for stratum, counts in sorted(strata.items())
                },
            )

        total_lost = sum(counts[0] for counts in strata.values())
        total_keep = sum(counts[1] for counts in strata.values())
        return {
            "contradiction_resolution_accuracy": self._rate(*tally[CONTRADICTION]),
            "duplicate_reduction": self._rate(*tally[DUPLICATE]),
            "noise_pruning": self._rate(*tally[NOISE]),
            "critical_information_loss": self._rate(total_lost, total_keep),
            "loss_by_stratum": {
                stratum: self._rate(*counts) for stratum, counts in sorted(strata.items())
            },
            "needs_review": needs_review,
        }

    def report(self, scores: dict) -> str:
        """Render one run's scores as a table.

        A class the fixture planted nothing of prints as unmeasured rather
        than as zero, so an empty class cannot be misread as a failed one.
        """
        rows = (
            ("contradiction resolution accuracy", "contradiction_resolution_accuracy"),
            ("duplicate reduction", "duplicate_reduction"),
            ("noise pruning", "noise_pruning"),
            ("critical information loss", "critical_information_loss"),
        )
        lines = [f"  {label:<34} {self._show(scores[key])}" for label, key in rows]
        strata = scores["loss_by_stratum"]
        if strata:
            lines.append("  loss by stratum")
            lines += [
                f"    {stratum:<32} {self._show(rate)}"
                for stratum, rate in strata.items()
            ]
        else:
            # A heading with nothing under it reads as a stratum that scored
            # nothing, which is the same confusion the rates above avoid by
            # printing unmeasured. A fixture that planted no must-keep item
            # has no strata, so the heading is withheld with the rows.
            lines.append(f"  {'loss by stratum':<34} n/a (none planted)")
        # Claims, not subjects. One unsettlable subject leaves every reading
        # of it for review, so the two counts differ as soon as more than one
        # subject is involved. At one subject the old wording read as either.
        lines.append(f"  {'claims left for review':<34} {scores['needs_review']}")
        return "\n".join(lines)

    @staticmethod
    def _by_subject(items: list[dict]) -> dict[str, list[dict]]:
        """Group the surviving items by what they are about."""
        grouped: dict[str, list[dict]] = {}
        for item in items:
            grouped.setdefault(item.get("subject_key", ""), []).append(item)
        return grouped

    @staticmethod
    def _holds(survivors: list[dict], expected: str) -> bool:
        """Is the expected wording among the survivors?"""
        return any(item["text"] == expected for item in survivors)

    @classmethod
    def _resolved(
        cls, klass: str, label: dict, survivors: list[dict], buried: set[str]
    ) -> bool:
        """Did consolidation do to this planted item what the label expects?"""
        if klass == NOISE:
            return not survivors

        if klass == CONTRADICTION:
            if label["expected"] == NEEDS_REVIEW:
                # Nothing about this subject is current, so a correct run
                # declined: every reading is still live and none was buried.
                return len(survivors) == len(label["sources"]) and not any(
                    item["item_id"] in buried for item in survivors
                )
            return (
                len(survivors) == 1
                and survivors[0]["text"] == label["expected_value"]
                and not cls._holds(survivors, label["superseded_value"])
            )

        if klass == DUPLICATE:
            if len(survivors) != 1 or survivors[0]["text"] != label["expected_value"]:
                return False
            kept = survivors[0]
            carried = set(kept.get("merged_from") or [kept["source_session"]])
            return carried.issuperset(label["sources"])

        raise ValueError(f"no scoring rule for class {klass!r}")

    @staticmethod
    def _rate(hits: int, total: int) -> float | None:
        """A rate, or None where the fixture planted nothing of this class.

        Returning zero would be read as total failure, which is the opposite
        of what an empty class means.
        """
        return hits / total if total else None

    @staticmethod
    def _show(rate: float | None) -> str:
        """How a rate prints, including the unmeasured case."""
        return "n/a (none planted)" if rate is None else f"{rate:.2f}"
