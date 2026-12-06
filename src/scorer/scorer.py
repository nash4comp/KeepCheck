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


class MustKeepLost(RuntimeError):
    """Raised when a must-keep item did not survive. A lost item fails the run."""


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
                f"A run that loses one has failed, whatever its other scores say."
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
        """Render one run's scores as a table."""
        lines = [
            f"  contradiction resolution accuracy  {scores['contradiction_resolution_accuracy']:.2f}",
            f"  duplicate reduction                {scores['duplicate_reduction']:.2f}",
            f"  noise pruning                      {scores['noise_pruning']:.2f}",
            f"  critical information loss          {scores['critical_information_loss']:.2f}",
            "  loss by stratum",
        ]
        lines += [
            f"    {stratum:<32} {rate:.2f}"
            for stratum, rate in scores["loss_by_stratum"].items()
        ]
        lines.append(f"  subjects left for review           {scores['needs_review']}")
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
    def _rate(hits: int, total: int) -> float:
        """A rate, or 0.0 where the fixture planted nothing of this class."""
        return hits / total if total else 0.0
