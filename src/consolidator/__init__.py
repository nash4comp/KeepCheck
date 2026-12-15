# Consolidator package (M5). The model classifies; these rules decide.
from .consolidator import PRECEDENCE, Consolidator
from .rules import (
    FACT,
    KEEP,
    NEEDS_REVIEW,
    TIE_REASON,
    TOMBSTONE,
    Decision,
    Promotion,
    merge_duplicates,
    normalize,
    promote_to_fact,
    resolve_contradictions,
)

__all__ = [
    "Consolidator",
    "FACT",
    "KEEP",
    "PRECEDENCE",
    "NEEDS_REVIEW",
    "TIE_REASON",
    "TOMBSTONE",
    "Decision",
    "Promotion",
    "merge_duplicates",
    "normalize",
    "promote_to_fact",
    "resolve_contradictions",
]
