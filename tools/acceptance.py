# Reads the acceptance thresholds for H1, H2 and H3 from the architecture document.
"""The project's acceptance criteria, taken from their one source of truth.

Before this module the three thresholds were literals: 0.80, 0.05 and 50,
written once in tools/make_summary.py so the results table could state them,
and again in tests/test_results_summary.py so the table could be checked.
Nothing held them together. Two copies of a number that decides whether a
project succeeded will eventually disagree, and the disagreement would show up
as a passing test over a wrong table.

Section 10 of docs/architecture.md now holds them, and this module reads that
table. A threshold changed in the document reaches the report and the tests at
once; a threshold changed anywhere else reaches nothing.

The document supplies the number as written as well as its value, because the
report prints "0.80" and "50" rather than "0.8" and "50.0". Rendering is not
this module's judgement to make: it belongs to whoever wrote the threshold.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "architecture.md"

HEADING = "## 10. Acceptance criteria"

# | H1 | <hypothesis> | <metric> >= <threshold> | <measured by> |
ROW = re.compile(
    r"^\|\s*(H\d)\s*\|[^|]*\|\s*([a-z_]+)\s*(>=|<=)\s*([0-9.]+)\s*\|",
    re.MULTILINE,
)


class Criterion(NamedTuple):
    """One hypothesis, its metric, and the threshold it must clear."""

    hypothesis_id: str
    metric: str
    operator: str
    threshold: float
    as_written: str

    def holds(self, value: float) -> bool:
        """Whether a measured value clears this threshold."""
        if self.operator == ">=":
            return value >= self.threshold
        if self.operator == "<=":
            return value <= self.threshold
        raise ValueError(f"unknown operator {self.operator!r} for {self.hypothesis_id}")


def criteria(spec: Path | None = None) -> dict[str, Criterion]:
    """Every acceptance criterion in section 10, by hypothesis id.

    Raises rather than returning what it managed to find. A caller handed an
    empty mapping would report no verdict at all, and a table with no verdict
    column reads as a table whose hypotheses were not tested.
    """
    text = (spec or SPEC).read_text(encoding="utf-8")
    head = text.find(HEADING)
    if head < 0:
        raise ValueError(f"{HEADING!r} is not in {(spec or SPEC).name}")

    found = {
        match.group(1): Criterion(
            hypothesis_id=match.group(1),
            metric=match.group(2),
            operator=match.group(3),
            threshold=float(match.group(4)),
            as_written=match.group(4),
        )
        for match in ROW.finditer(text[head:])
    }
    if not found:
        raise ValueError(f"{HEADING!r} holds no readable threshold row")
    return found
