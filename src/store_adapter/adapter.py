# Memory Store Adapter (M7): append-only original, copy-on-write writes, tombstone deletion.
"""Memory Store Adapter (M7).

Implements FR-06 and FR-07. Only this module performs a durable write. No other
module may touch the store directly, which is what makes copy-on-write and
tombstone deletion impossible to bypass by changing a prompt or a pruning rule.

Three properties are enforced here.

Copy-on-write. Consolidation reads the original and writes to a copy, so a bad
run is recoverable and a run can be repeated against an identical starting
point. The original digest is taken when a run begins and checked when it ends
(NFR-03), and the check runs on every execution rather than only in tests.

Tombstone deletion. Nothing is physically removed. A deletion appends a record
carrying the reason, so consolidation errors are reversible and every deletion
is auditable (NFR-04).

Provenance. An item without a source session and a trust level is rejected,
because an item whose origin is unknown cannot be judged later (FR-07).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

# untrusted_transcript is what anything extracted from a call starts as.
# corroborated_fact is what a deterministic rule may raise it to (FR-13); no
# model can assign it and no component but the consolidator writes it.
# agent_authored is for items the system wrote about itself.
TRUST_LEVELS = (
    "untrusted_transcript", "corroborated_fact", "agent_authored",
)


class ProvenanceMissing(ValueError):
    """Raised when a write omits its source session or trust level."""


class OriginalStoreModified(RuntimeError):
    """Raised when the original store changed during a run."""


class RunNotStarted(RuntimeError):
    """Raised when a write is attempted before begin_run."""


@dataclass(frozen=True)
class MemoryItem:
    """One memory item. Provenance travels with the item, not beside it.

    subject_key is what the item is about, carried so the item can be found by
    subject rather than by matching its wording. source_session is the session
    the wording came from. merged_from is set
    only on an item that absorbed duplicates, and then lists every session
    that produced it, the survivor's own included. Consolidation would
    otherwise discard the sessions it merged away, and an erasure request
    cannot be honoured for a call whose contribution is no longer recorded.
    """

    item_id: str
    text: str
    source_session: str
    trust: str
    subject_key: str = ""
    merged_from: tuple[str, ...] = ()


class MemoryStoreAdapter:
    """The only component that writes durably."""

    ORIGINAL = Path("original") / "items.jsonl"
    CONSOLIDATED = Path("consolidated") / "items.jsonl"

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._original = self.root / self.ORIGINAL
        self._consolidated = self.root / self.CONSOLIDATED
        self._original.parent.mkdir(parents=True, exist_ok=True)
        self._consolidated.parent.mkdir(parents=True, exist_ok=True)
        self._baseline: str | None = None

    def append_original(self, item: MemoryItem) -> None:
        """Append to the original store. Used to seed; never during a run."""
        self._require_provenance(item)
        self._append(self._original, asdict(item))

    def original_digest(self) -> str:
        """SHA-256 of the original store, or of nothing if it does not exist."""
        data = self._original.read_bytes() if self._original.exists() else b""
        return hashlib.sha256(data).hexdigest()

    def begin_run(self) -> str:
        """Record the original digest and copy the original into the work area."""
        self._baseline = self.original_digest()
        source = self._original.read_bytes() if self._original.exists() else b""
        self._consolidated.write_bytes(source)
        return self._baseline

    def write(self, item: MemoryItem) -> None:
        """Write one item to the consolidated copy."""
        self._require_run()
        self._require_provenance(item)
        self._append(self._consolidated, asdict(item))

    def delete(self, item_id: str, reason: str) -> None:
        """Mark an item deleted by appending a tombstone, never by removing it."""
        self._require_run()
        if not reason:
            raise ProvenanceMissing("a deletion must carry its reason (NFR-04)")
        self._append(
            self._consolidated,
            {"item_id": item_id, "deleted": True, "reason": reason},
        )

    def end_run(self) -> None:
        """Verify the original store is byte-identical to where the run began."""
        self._require_run()
        if self.original_digest() != self._baseline:
            raise OriginalStoreModified(
                "the original store changed during the run; the whole safety "
                "argument rests on consolidation touching only a copy (NFR-03)"
            )
        self._baseline = None

    def items(self, *, include_deleted: bool = False) -> list[dict]:
        """Fold the consolidated log into current state, latest record winning."""
        state: dict[str, dict] = {}
        for record in self._read(self._consolidated):
            state[record["item_id"]] = record
        if include_deleted:
            return list(state.values())
        return [r for r in state.values() if not r.get("deleted")]

    def original_items(self) -> list[dict]:
        """Every item in the original store, as it stood before the run.

        FR-10 asks what consolidation gained, which can only be answered by
        putting the same question to both stores. The original is append only
        and carries no tombstones, so every reading it ever held is still
        there and the comparison has something to compare against.
        """
        return self._read(self._original)

    def tombstones(self) -> list[dict]:
        """Every deletion record, so that a deletion is auditable."""
        return [r for r in self._read(self._consolidated) if r.get("deleted")]

    def _require_run(self) -> None:
        if self._baseline is None:
            raise RunNotStarted("call begin_run before writing")

    @staticmethod
    def _require_provenance(item: MemoryItem) -> None:
        if not item.source_session:
            raise ProvenanceMissing(f"item {item.item_id} has no source session")
        if item.trust not in TRUST_LEVELS:
            raise ProvenanceMissing(
                f"item {item.item_id} has trust {item.trust!r}; "
                f"expected one of {TRUST_LEVELS}"
            )

    @staticmethod
    def _append(path: Path, record: dict) -> None:
        line = json.dumps(record, sort_keys=True, ensure_ascii=False)
        with path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")

    @staticmethod
    def _read(path: Path) -> list[dict]:
        if not path.exists():
            return []
        return [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
