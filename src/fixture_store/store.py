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

The scorer does have to read the labels, so the store is opened under an
identity. It defaults to the pipeline, which cannot. Reading the labels takes
an explicit scorer identity at the call site, which makes the one component
allowed to see ground truth visible in the code rather than implied by it.
A default of scorer would hand the privilege to every caller that forgot to
think about it, and the measurement would quietly stop meaning anything.
"""

from __future__ import annotations

import json
from pathlib import Path

TRANSCRIPTS_DIR = "fixtures/transcripts"
LABELS_DIR = "fixtures/labels"

# What a model would classify in each session, held beside the transcripts and
# readable by the pipeline identity. This is not the answer key. It carries the
# four classification keys a provider would return and says nothing about which
# items are marked must-keep, which reading of a contradiction is current, or
# what class the fixture planted an item as. Those stay in LABELS_DIR, where the
# pipeline cannot reach them (NFR-06). Keeping the stand-in responses here is
# what lets the fixture grow past the handful a literal in a script can hold.
MODEL_RESPONSES_DIR = "fixtures/model_responses"

# Which statements an agent read back and a caller affirmed, by session. This
# stands in for a CRM's confirmation flags, not for anything in the transcript,
# and it lives here rather than in the transcript for two reasons.
#
# The transcript contract is frozen at 1.0.0 and says that changing it requires
# a major version and a re-run of every measurement taken under the old one.
# A readback flag is new information, so adding it to a turn would be that
# change. The freeze is not a formality: the pipeline and the scorer are both
# built against the contract, which is why it was frozen before either existed.
#
# It is also the more accurate placement. A transcript records what was said;
# whether an agent verified a field against a form is recorded by the system
# holding the form. Those are different systems, and the stub stands in for
# more than one of them.
#
# Like the responses, this is not ground truth. It says the agent confirmed a
# subject, not that the statement is correct or that the fixture planted it as
# must-keep. The pipeline identity may read it (FR-13).
CONFIRMATIONS_DIR = "fixtures/confirmations"

PIPELINE = "pipeline"
SCORER = "scorer"
IDENTITIES = (PIPELINE, SCORER)


class LabelAccessDenied(PermissionError):
    """Raised when the pipeline identity attempts to reach the label store."""


class FixtureStore:
    """Read-only access to the transcript fixtures under one repository root."""

    def __init__(self, root: Path | str, *, identity: str = PIPELINE) -> None:
        if identity not in IDENTITIES:
            raise ValueError(f"identity {identity!r} is not one of {IDENTITIES}")
        self.identity = identity
        self.root = Path(root).resolve()
        self._transcripts = (self.root / TRANSCRIPTS_DIR).resolve()
        self._labels = (self.root / LABELS_DIR).resolve()
        self._responses = (self.root / MODEL_RESPONSES_DIR).resolve()
        self._confirmations = (self.root / CONFIRMATIONS_DIR).resolve()

    def guard(self, path: Path | str) -> Path:
        """Return the resolved path, or refuse it if this identity may not read it."""
        resolved = Path(path).resolve()
        in_labels = resolved == self._labels or self._labels in resolved.parents
        if in_labels and self.identity != SCORER:
            raise LabelAccessDenied(
                f"the {self.identity} identity holds no credential for {LABELS_DIR} "
                f"(NFR-06); refused: {resolved}"
            )
        return resolved

    def open_json(self, path: Path | str) -> dict:
        """Load one JSON file after the label guard has cleared its path."""
        return json.loads(self.guard(path).read_text(encoding="utf-8"))

    def load_transcript_fixture(self, fixture_id: str) -> dict:
        """Load one transcript fixture by id."""
        return self.open_json(self._transcripts / f"{fixture_id}.json")

    def load_label_fixture(self, fixture_id: str) -> dict:
        """Load one label fixture by id. Refused unless the identity is scorer."""
        return self.open_json(self._labels / f"{fixture_id}.labels.json")

    def load_model_responses(self, fixture_id: str) -> dict[str, list[dict]]:
        """Load the stand-in model responses for one fixture, keyed by session.

        Returns an empty mapping when the fixture has no response file, so a
        transcript can exist before its classifications do.
        """
        path = self._responses / f"{fixture_id}.responses.json"
        if not path.exists():
            return {}
        return self.open_json(path)["sessions"]

    def load_confirmations(self, fixture_id: str) -> dict[str, list[str]]:
        """Load which subjects were read back and affirmed, keyed by session.

        Returns an empty mapping when a fixture has no confirmation file,
        which is the common case: most calls confirm nothing, and FR-13's
        other route needs no record at all.
        """
        path = self._confirmations / f"{fixture_id}.confirmations.json"
        if not path.exists():
            return {}
        return self.open_json(path)["sessions"]

    def list_fixture_ids(self) -> list[str]:
        """Return the transcript fixture ids present, in sorted order."""
        return sorted(p.stem for p in self._transcripts.glob("*.json"))

    @property
    def labels_dir(self) -> Path:
        """The label directory path. Exposed so a test can prove the guard works."""
        return self._labels
