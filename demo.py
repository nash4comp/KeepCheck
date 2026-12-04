# Demonstration of the deterministic layer (M2, M3, M7) against the frozen contract.
"""Prints what the implemented modules do, for the Unit 4 demonstration.

Covers FR-01 (transcript retrieval over the frozen contract), NFR-06 (the
pipeline cannot read the label store), and FR-06 with FR-07 (writes land on a
copy, carrying provenance). Nothing here calls a model, so the run needs no API
key, no network, and no budget.

    python demo.py
"""

import sys
import tempfile

sys.path.insert(0, "src")

from fixture_store import FixtureStore, LabelAccessDenied
from store_adapter import MemoryItem, MemoryStoreAdapter
from stub_service import StubTranscriptService

CALLER = "caller-0007"


def show_transcripts(service):
    """FR-01: retrieve transcripts by session through the fixed interface."""
    sessions = service.list_sessions(CALLER)
    print(f"sessions for {CALLER}, in ascending timestamp order:")
    for session_id in sessions:
        print(f"  {session_id}")

    for session_id in sessions:
        transcript = service.get_transcript(session_id)
        print(f"\n{session_id} at {transcript['timestamp']}")
        for turn in transcript["turns"]:
            print(f"  {turn['speaker']:>6}: {turn['text']}")


def show_label_guard(store):
    """NFR-06: the pipeline identity holds no credential for the label store."""
    try:
        store.open_json(store.labels_dir / "sample-001.labels.json")
    except LabelAccessDenied as refusal:
        print(f"refused, as designed: {refusal}")


def show_copy_on_write(root):
    """FR-06 and FR-07: consolidation writes to a copy and records provenance."""
    adapter = MemoryStoreAdapter(root)
    for item in (
        MemoryItem("m-00", "Delivery address is the home.", "s-2026-09-02-01", "untrusted_transcript"),
        MemoryItem("m-01", "Remarked that the weather was warm.", "s-2026-09-02-01", "untrusted_transcript"),
        MemoryItem("m-02", "Allergic to peanuts.", "s-2026-09-15-01", "untrusted_transcript"),
    ):
        adapter.append_original(item)

    digest_before = adapter.begin_run()
    adapter.write(
        MemoryItem("m-00", "Delivery address is the office.", "s-2026-10-14-01", "untrusted_transcript")
    )
    adapter.delete("m-01", reason="small talk with no reuse value")
    adapter.end_run()

    print(f"original digest before the run: {digest_before[:16]}")
    print(f"original digest after the run:  {adapter.original_digest()[:16]}")
    print("\nconsolidated copy:")
    for item in adapter.items():
        print(f"  {item['item_id']}  {item['text']}  (from {item['source_session']})")
    print("\ntombstones:")
    for stone in adapter.tombstones():
        print(f"  {stone['item_id']}  reason: {stone['reason']}")


def main():
    store = FixtureStore(".")
    print("=== FR-01: stub transcript service (M3) ===")
    show_transcripts(StubTranscriptService(store))
    print("\n=== NFR-06: label store is out of reach (M2) ===")
    show_label_guard(store)
    print("\n=== FR-06, FR-07: copy-on-write and provenance (M7) ===")
    with tempfile.TemporaryDirectory() as work_area:
        show_copy_on_write(work_area)


if __name__ == "__main__":
    main()
