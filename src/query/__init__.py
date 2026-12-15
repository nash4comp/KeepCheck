# Query layer (FR-10). Asks both stores the same question; reads no labels.
"""Query comparison (FR-10). See comparator.py for what the verdicts mean."""

from query.comparator import (
    DEFERRED,
    DEGRADED,
    IMPROVED,
    UNACCOUNTED,
    UNCHANGED,
    VERDICTS,
    SubjectComparison,
    answer,
    compare,
    subjects,
    summarize,
)

__all__ = [
    "DEFERRED",
    "DEGRADED",
    "IMPROVED",
    "UNACCOUNTED",
    "UNCHANGED",
    "VERDICTS",
    "SubjectComparison",
    "answer",
    "compare",
    "subjects",
    "summarize",
]
