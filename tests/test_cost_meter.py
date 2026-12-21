# Black-box tests for the Cost Meter (M9): what it reports and what it refuses.
"""Tests for M9.

The negative tests matter more than the arithmetic here. A cost figure is the
easiest number in this project to produce and the hardest to check, so the
meter has to refuse to produce one without a citable price, and it has to say
"never" rather than a large number when consolidation does not pay for itself.
"""

from __future__ import annotations

import json

import pytest

from cost_meter import (
    CostReport,
    Rates,
    RatesUnavailable,
    memory_tokens,
    transcript_tokens,
)
from model_adapter import UsageReport

# Test level: the subject is M9; the adapter import is a usage type, not a collaborator (FR-14).
pytestmark = pytest.mark.unit

RATES = Rates(
    model="test-model",
    input_per_million=1.0,
    output_per_million=10.0,
    currency="USD",
    source_url="https://example.invalid/pricing",
    retrieved="2026-12-15",
)


def report(**overrides) -> CostReport:
    """A report with workable defaults, so a test names only its subject."""
    fields = {
        "rates": RATES,
        "usage": UsageReport(calls=2, input_tokens=1_000, output_tokens=100),
        "sessions": 4,
        "baseline_tokens_per_session": 1_000,
        "memory_tokens_per_session": 100,
    }
    fields.update(overrides)
    return CostReport(**fields)


def write_rates(tmp_path, document: dict):
    path = tmp_path / "rates.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_a_cost_without_a_rate_card_is_refused(tmp_path):
    """No price, no number. A default price would look like a measurement."""
    with pytest.raises(RatesUnavailable):
        Rates.load(tmp_path / "absent.json")


def test_a_rate_card_without_a_source_is_refused(tmp_path):
    """A price a reader cannot check is not a citable price."""
    path = write_rates(tmp_path, {
        "model": {
            "id": "test-model",
            "input_per_million": 1.0,
            "output_per_million": 10.0,
        },
        "source": {"url": "https://example.invalid/pricing"},
    })
    with pytest.raises(RatesUnavailable) as caught:
        Rates.load(path)
    assert "retrieved" in str(caught.value)


def test_a_pending_price_is_refused(tmp_path):
    """A placeholder left in the card must not be priced as if it were real."""
    path = write_rates(tmp_path, {
        "model": {
            "id": "test-model",
            "input_per_million": "PENDING",
            "output_per_million": 10.0,
        },
        "source": {
            "url": "https://example.invalid/pricing",
            "retrieved": "2026-12-15",
        },
    })
    with pytest.raises(RatesUnavailable) as caught:
        Rates.load(path)
    assert "input_per_million" in str(caught.value)


def test_the_repository_rate_card_is_loadable_and_cited():
    """The card this project ships is priced and carries its provenance."""
    rates = Rates.load("config/rates.json")
    assert rates.input_per_million > 0
    assert rates.source_url.startswith("https://")
    assert rates.retrieved


def test_input_and_output_are_priced_separately():
    """Output costs more than input, so one rate for both would understate."""
    usage = UsageReport(calls=1, input_tokens=1_000_000, output_tokens=0)
    assert RATES.cost(usage) == pytest.approx(1.0)
    flipped = UsageReport(calls=1, input_tokens=0, output_tokens=1_000_000)
    assert RATES.cost(flipped) == pytest.approx(10.0)


def test_cost_per_session_divides_by_the_sessions_consumed():
    """Spend is spread over the sessions it read, not over the fixtures."""
    result = report(sessions=4)
    assert result.cost_per_session == pytest.approx(result.total_cost / 4)


def test_a_run_with_no_sessions_reports_no_per_session_cost():
    """None, not zero. A run that read nothing has no per-session figure."""
    assert report(sessions=0).cost_per_session is None


def test_the_saving_is_priced_at_the_input_rate():
    """The saving is in what an agent reads, so it is priced as input."""
    result = report(
        baseline_tokens_per_session=1_000_100,
        memory_tokens_per_session=100,
    )
    assert result.tokens_saved_per_session == 1_000_000
    assert result.saving_per_session == pytest.approx(1.0)


def test_break_even_is_the_sessions_needed_to_recover_the_spend():
    """Spend divided by saving, rounded up: a part session does not count."""
    result = report(
        usage=UsageReport(calls=1, input_tokens=2_500_000, output_tokens=0),
        baseline_tokens_per_session=1_000_000,
        memory_tokens_per_session=0,
    )
    assert result.total_cost == pytest.approx(2.5)
    assert result.saving_per_session == pytest.approx(1.0)
    assert result.break_even_sessions == 3


def test_consolidation_that_saves_nothing_never_breaks_even():
    """None, not a very large number.

    A store no smaller than the history it replaces is never recovered. A huge
    session count would read as a slow payback rather than as no payback.
    """
    result = report(
        baseline_tokens_per_session=100,
        memory_tokens_per_session=100,
    )
    assert result.tokens_saved_per_session == 0
    assert result.break_even_sessions is None


def test_a_store_larger_than_the_history_reports_a_negative_saving():
    """Not clamped to zero. Consolidation can make the read bigger."""
    result = report(
        baseline_tokens_per_session=100,
        memory_tokens_per_session=400,
    )
    assert result.tokens_saved_per_session == -300
    assert result.break_even_sessions is None


def test_the_record_states_that_every_figure_is_an_estimate():
    """The basis travels with the number, into the saved file as well."""
    record = report().as_dict()
    assert "estimate" in record["basis"]
    assert "billed" in record["basis"]
    assert record["rate_source"] == RATES.source_url
    assert record["rate_retrieved"] == RATES.retrieved


def test_the_baseline_counts_spoken_text_not_the_fixture_wrapper():
    """Counting the JSON wrapper would inflate the saving it divides."""
    transcripts = [{
        "session_id": "s-1",
        "timestamp": "2026-01-01T00:00:00Z",
        "turns": [
            {"speaker": "caller", "text": "abcd"},
            {"speaker": "agent", "text": "efgh"},
        ],
    }]
    assert transcript_tokens(transcripts) == 2


def test_memory_tokens_count_the_item_text():
    """What an agent reads from the store is the item text."""
    assert memory_tokens([{"text": "abcd"}, {"text": "efgh"}]) == 2
