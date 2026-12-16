# Cost Meter (M9): per-stage cost and a break-even session count (FR-09).
"""Cost Meter (M9).

Implements FR-09. Reports what consolidation cost and after how many sessions
it pays for itself.

Every figure here is an estimate and says so. Two separate approximations sit
underneath it, and collapsing them into a number called "cost" would hide both.

The token counts are approximate. They come from the character-per-token ratio
in model_adapter, not from a tokenizer, because the tokenizer that matters
belongs to the provider and this project has not called one. The counts scale
with real text, so they are not invented, but they are not exact either.

The unit price is published, not billed. It is copied from the provider's
pricing page into config/rates.json with the date it was read. No run in this
repository has been invoiced, so there is no observed cost to compare against.

The break-even figure is the point of the module. A project that only reported
spend would answer "what did consolidation cost" and leave the question the
research asks untouched, which is whether it is worth doing. Break-even needs a
saving to divide into, and the saving is the difference between what a session
costs an agent with no memory, which must re-read the raw transcript history,
and what it costs one that reads a consolidated store instead. Both sides are
measured from the fixtures rather than assumed, because an assumed baseline
would let the answer be chosen in advance.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from model_adapter import UsageReport, count_tokens

DEFAULT_RATES_PATH = "config/rates.json"
PER_MILLION = 1_000_000


class RatesUnavailable(RuntimeError):
    """Raised when no priced rate card is available.

    A cost reported without a citable source is worse than no cost at all: it
    looks like a measurement and cannot be checked. The meter refuses rather
    than falling back to a default price.
    """


@dataclass(frozen=True)
class Rates:
    """A published price list, with the provenance needed to cite it."""

    model: str
    input_per_million: float
    output_per_million: float
    currency: str
    source_url: str
    retrieved: str

    @classmethod
    def load(cls, path: Path | str = DEFAULT_RATES_PATH) -> "Rates":
        """Read the rate card, refusing anything that is not fully priced."""
        rates_path = Path(path)
        if not rates_path.exists():
            raise RatesUnavailable(
                f"no rate card at {rates_path}; cost cannot be "
                f"estimated without a published price and the date "
                f"it was read"
            )
        document = json.loads(rates_path.read_text(encoding="utf-8"))
        model = document.get("model", {})
        source = document.get("source", {})

        values = {
            "input_per_million": model.get("input_per_million"),
            "output_per_million": model.get("output_per_million"),
            "model": model.get("id"),
            "source_url": source.get("url"),
            "retrieved": source.get("retrieved"),
        }
        absent = (None, "PENDING")
        missing = [
            key for key, value in values.items() if value in absent
        ]
        if missing:
            raise RatesUnavailable(
                f"{rates_path} is missing "
                f"{', '.join(sorted(missing))}; a cost figure needs a price "
                f"and a source a reader can check"
            )

        return cls(
            currency=document.get("currency", "USD"),
            **values,
        )

    def cost(self, usage: UsageReport) -> float:
        """What this usage would cost at these rates."""
        return (
            usage.input_tokens * self.input_per_million
            + usage.output_tokens * self.output_per_million
        ) / PER_MILLION


@dataclass(frozen=True)
class CostReport:
    """What one run cost, and when it would pay for itself."""

    rates: Rates
    usage: UsageReport
    sessions: int
    baseline_tokens_per_session: int
    memory_tokens_per_session: int
    # Both are per session because both are what one session reads. An agent
    # with no memory re-reads the whole history every time it is called, so its
    # per-session read is the entire transcript set; an agent with a
    # consolidated store reads that store instead. The two are therefore
    # comparable, which is the only reason a break-even figure means anything.

    @property
    def total_cost(self) -> float:
        """The estimated cost of the consolidation run."""
        return self.rates.cost(self.usage)

    @property
    def cost_per_session(self) -> float | None:
        """Consolidation cost divided across the sessions it consumed."""
        return self.total_cost / self.sessions if self.sessions else None

    @property
    def tokens_saved_per_session(self) -> int:
        """How much smaller a consolidated read is than a raw history read.

        Negative when consolidation produced more text than it replaced, which
        is a real outcome worth reporting rather than clamping to zero.
        """
        return (
            self.baseline_tokens_per_session
            - self.memory_tokens_per_session
        )

    @property
    def saving_per_session(self) -> float:
        """What that reduction is worth per session, at the input rate.

        Priced at the input rate because the saving is in what the agent reads,
        not in what it writes.
        """
        return (
            self.tokens_saved_per_session * self.rates.input_per_million
        ) / PER_MILLION

    @property
    def break_even_sessions(self) -> int | None:
        """Sessions before the consolidation spend is recovered.

        None when consolidation saves nothing per session, because there is no
        number of sessions at which it pays for itself. Reporting a very large
        number instead would imply the recovery is merely slow.
        """
        if self.saving_per_session <= 0:
            return None
        return math.ceil(self.total_cost / self.saving_per_session)

    def as_dict(self) -> dict:
        """A JSON-ready record, carrying the basis of every figure."""
        return {
            "basis": (
                "rate-card estimate applied to approximate token counts; no "
                "provider call has been billed"
            ),
            "model": self.rates.model,
            "currency": self.rates.currency,
            "rate_source": self.rates.source_url,
            "rate_retrieved": self.rates.retrieved,
            "input_per_million": self.rates.input_per_million,
            "output_per_million": self.rates.output_per_million,
            "model_calls": self.usage.calls,
            "input_tokens": self.usage.input_tokens,
            "output_tokens": self.usage.output_tokens,
            "total_cost": round(self.total_cost, 8),
            "cost_per_session": _round(self.cost_per_session, 8),
            "sessions": self.sessions,
            "baseline_tokens_per_session": self.baseline_tokens_per_session,
            "memory_tokens_per_session": self.memory_tokens_per_session,
            "tokens_saved_per_session": self.tokens_saved_per_session,
            "saving_per_session": round(self.saving_per_session, 8),
            "break_even_sessions": self.break_even_sessions,
        }


def _round(value: float | None, places: int) -> float | None:
    """Round, keeping None distinct from zero."""
    return None if value is None else round(value, places)


def transcript_tokens(transcripts: list[dict]) -> int:
    """Tokens in the raw turn text of these transcripts.

    This is what an agent with no memory re-reads: the conversation itself,
    not the JSON wrapper the fixture happens to be stored in. Counting the
    wrapper would inflate the baseline and flatter the break-even figure.
    """
    return sum(
        count_tokens(turn["text"])
        for transcript in transcripts
        for turn in transcript["turns"]
    )


def memory_tokens(items: list[dict]) -> int:
    """Tokens in the consolidated memory an agent reads instead."""
    return sum(count_tokens(item["text"]) for item in items)
