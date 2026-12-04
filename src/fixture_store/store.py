# Fixture Store (M2): serves transcripts and refuses every path inside the label store.
"""Fixture Store (M2).

Loads synthetic transcripts for the pipeline. It must never load ground-truth
labels: a pipeline that can see which items are marked must-keep would protect
exactly those items, and the reported loss rate would approach zero for the
wrong reason (NFR-06).

In the deployed design that separation is enforced by credentials, because a
convention can be broken by a later refactor without anyone noticing. At this
stage the store itself refuses to resolve any path inside the label directory,
so the breach fails at the moment it is introduced rather than at review time.
"""

from __future__ import annotations

import json
from pathlib import Path

TRANSCRIPTS_DIR = "fixtures/transcripts"
LABELS_DIR = "fixtures/labels"


class LabelAccessDenied(PermissionError):
    """Raised when the pipeline identity attempts to reach the label store."""


class FixtureStore:
    """Read-only access to the transcript fixtures under one repository root."""

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()
        self._transcripts = (self.root / TRANSCRIPTS_DIR).resolve()
        self._labels = (self.root / LABELS_DIR).resolve()

    def guard(self, path: Path | str) -> Path:
        """Return the resolved path, or refuse it if it lies in the label store."""
        resolved = Path(path).resolve()
        if resolved == self._labels or self._labels in resolved.parents:
            raise LabelAccessDenied(
                f"the pipeline identity holds no credential for {LABELS_DIR} "
                f"(NFR-06); refused: {resolved}"
            )
        return resolved

    def open_json(self, path: Path | str) -> dict:
        """Load one JSON file after the label guard has cleared its path."""
        return json.loads(self.guard(path).read_text(encoding="utf-8"))

    def load_transcript_fixture(self, fixture_id: str) -> dict:
        """Load one transcript fixture by id."""
        return self.open_json(self._transcripts / f"{fixture_id}.json")

    def list_fixture_ids(self) -> list[str]:
        """Return the transcript fixture ids present, in sorted order."""
        return sorted(p.stem for p in self._transcripts.glob("*.json"))

    @property
    def labels_dir(self) -> Path:
        """The label directory path. Exposed so a test can prove the guard works."""
        return self._labels
