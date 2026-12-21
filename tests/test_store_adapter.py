# Memory Store Adapter tests (M7): original immutability, tombstones and provenance.
"""Memory Store Adapter tests (M7), guarding NFR-03, NFR-04 and FR-07.

Immutability is tested first on purpose. The whole safety argument rests on
consolidation touching only a copy; if that is ever violated a bad run becomes
unrecoverable and the project loses the one property that makes the experiment
safe to repeat.
"""

import pytest

from store_adapter import (
    MemoryItem,
    MemoryStoreAdapter,
    OriginalStoreModified,
    ProvenanceMissing,
    RunNotStarted,
)

# Test level: the subject is M7's copy-on-write and tombstone writes (FR-14).
pytestmark = pytest.mark.unit


def seed(adapter, count=3):
    for index in range(count):
        adapter.append_original(
            MemoryItem(
                item_id=f"m-{index:02d}",
                text=f"original claim {index}",
                source_session="s-2026-09-02-01",
                trust="untrusted_transcript",
            )
        )


@pytest.fixture
def adapter(tmp_path):
    return MemoryStoreAdapter(tmp_path / "store")


def test_original_store_immutable(adapter):
    """The original store is byte-identical before and after a run."""
    seed(adapter)
    before_bytes = (adapter.root / adapter.ORIGINAL).read_bytes()
    before_digest = adapter.begin_run()

    adapter.write(
        MemoryItem(
            item_id="m-00",
            text="delivery address is the office",
            source_session="s-2026-10-14-01",
            trust="untrusted_transcript",
        )
    )
    adapter.delete("m-01", reason="small talk with no reuse value")
    adapter.end_run()

    assert adapter.original_digest() == before_digest
    assert (adapter.root / adapter.ORIGINAL).read_bytes() == before_bytes


def test_run_fails_when_the_original_is_touched(adapter):
    seed(adapter)
    adapter.begin_run()
    with (adapter.root / adapter.ORIGINAL).open("a", encoding="utf-8") as handle:
        handle.write('{"item_id": "smuggled"}\n')

    with pytest.raises(OriginalStoreModified):
        adapter.end_run()


def test_deletion_leaves_tombstone(adapter):
    """No item disappears without a record carrying the reason."""
    seed(adapter)
    adapter.begin_run()
    adapter.delete("m-01", reason="duplicate of m-00")
    adapter.end_run()

    assert "m-01" not in {item["item_id"] for item in adapter.items()}
    assert "m-01" in {item["item_id"] for item in adapter.items(include_deleted=True)}
    assert adapter.tombstones() == [
        {"item_id": "m-01", "deleted": True, "reason": "duplicate of m-00"}
    ]


def test_consolidated_copy_starts_from_the_original(adapter):
    seed(adapter)
    adapter.begin_run()
    assert len(adapter.items()) == 3
    adapter.end_run()


def test_later_write_supersedes_the_earlier_one(adapter):
    seed(adapter, count=1)
    adapter.begin_run()
    adapter.write(
        MemoryItem(
            item_id="m-00",
            text="delivery address is the office",
            source_session="s-2026-10-14-01",
            trust="untrusted_transcript",
        )
    )
    adapter.end_run()

    current = adapter.items()
    assert len(current) == 1
    assert current[0]["text"] == "delivery address is the office"
    assert current[0]["source_session"] == "s-2026-10-14-01"


def test_provenance_is_required_on_every_item(adapter):
    adapter.begin_run()
    with pytest.raises(ProvenanceMissing):
        adapter.write(
            MemoryItem("m-99", "no source", source_session="", trust="agent_authored")
        )
    with pytest.raises(ProvenanceMissing):
        adapter.write(
            MemoryItem("m-99", "bad trust", "s-2026-09-02-01", trust="trusted")
        )


def test_deletion_requires_a_reason(adapter):
    adapter.begin_run()
    with pytest.raises(ProvenanceMissing):
        adapter.delete("m-00", reason="")


def test_write_before_begin_run_is_rejected(adapter):
    with pytest.raises(RunNotStarted):
        adapter.write(
            MemoryItem("m-00", "text", "s-2026-09-02-01", "untrusted_transcript")
        )
