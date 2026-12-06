# Consolidator package (M5). The model classifies; these rules decide.
from .rules import (
    KEEP,
    NEEDS_REVIEW,
    TIE_REASON,
    TOMBSTONE,
    Decision,
    merge_duplicates,
    normalize,
    resolve_contradictions,
)

__all__ = [
    "KEEP",
    "NEEDS_REVIEW",
    "TIE_REASON",
    "TOMBSTONE",
    "Decision",
    "merge_duplicates",
    "normalize",
    "resolve_contradictions",
]
