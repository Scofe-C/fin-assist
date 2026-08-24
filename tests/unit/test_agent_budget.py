"""The five limits, and the cost arithmetic behind two of them.

Pure, so every case runs without a model or a clock that actually advances. The
injected clock is what makes the wall-clock limit testable at all -- the
alternative is a test that sleeps for 45 seconds.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.agent.budget import (
    PRICING,
    Budget,
    BudgetSpec,
    UnknownModelError,
    Usage,
    cost_of,
    preset_for,
    scaled,
)


class FakeClock:
    """Monotonic nanoseconds, advanced by hand."""

    def __init__(self) -> None:
        self.ns = 0

    def __call__(self) -> int:
        return self.ns

    def advance_ms(self, ms: int) -> None:
        self.ns += ms * 1_000_000


def budget(spec: BudgetSpec, clock: FakeClock | None = None) -> Budget:
    return Budget(spec, "claude-opus-5", clock=clock or FakeClock())


def test_a_fresh_budget_is_not_violated():
    assert budget(preset_for("chat")).violated() is None


def test_the_three_triggers_have_the_budgets_the_design_specifies():
    """Transcribed from Block 04 section 3. Asserted because a silently edited
    limit is a cost or latency change nobody reviewed.

    chat's cost ceiling moved from 0.05 to 0.08 in Unit 31, and it moved because
    this test made somebody say so: a turn that loads a skill and then makes three
    data calls measured $0.0518 and $0.0567, so every such turn ended
    `budget_exceeded` -- and, worse, `can_afford_round_trip` reads the same number,
    so the correction retry was unaffordable exactly when it was needed."""
    chat, report, evaluation = (preset_for(t) for t in ("chat", "report", "eval"))

    assert (chat.max_tool_calls, chat.max_tokens_total) == (10, 60_000)
    assert (chat.max_cost_usd, chat.max_wall_ms, chat.max_compactions) == (
        Decimal("0.08"),
        45_000,
        2,
    )
    assert (report.max_tool_calls, report.max_compactions) == (20, 1)
    # Zero, and this is the load-bearing one: an eval that compacts is measuring a
    # different context assembly from the one it was recorded against.
    assert evaluation.max_compactions == 0


def test_an_unknown_trigger_is_an_error_not_a_default():
    with pytest.raises(KeyError):
        preset_for("cron")


# -- cost -------------------------------------------------------------------


def test_cost_is_decimal_all_the_way_down():
    """Money, so no float anywhere on the path. Asserting the type as well as the
    value because a float that happens to print correctly is the failure mode."""
    price = cost_of(Usage(input_tokens=1_000_000, output_tokens=0), "claude-opus-5")
    assert isinstance(price, Decimal)
    assert price == Decimal("5.000000")


def test_output_tokens_cost_five_times_input():
    inp = cost_of(Usage(input_tokens=1_000_000), "claude-opus-5")
    out = cost_of(Usage(output_tokens=1_000_000), "claude-opus-5")
    assert out == inp * 5


def test_a_cache_read_is_a_tenth_of_an_uncached_read_not_free():
    """The distinction the budget rests on. Free would mean a turn with a huge
    cached prefix reported as costless, and the cost cap would never bind."""
    read = cost_of(Usage(cache_read_input_tokens=1_000_000), "claude-opus-5")
    assert read == Decimal("0.500000")
    assert read > 0


def test_a_cache_write_costs_more_than_an_uncached_read():
    """Writing the cache is a premium, and a budget that ignored it would
    understate the first turn of every thread."""
    write = cost_of(Usage(cache_creation_input_tokens=1_000_000), "claude-opus-5")
    assert write == Decimal("6.250000")


def test_an_unpriced_model_refuses_rather_than_costing_zero():
    """Defaulting to zero would make every cost check pass and every recorded
    cost a lie -- the two failures compound, because the run that overspent also
    reports that it did not."""
    with pytest.raises(UnknownModelError):
        cost_of(Usage(input_tokens=1), "some-model-we-have-not-priced")


def test_cost_is_quantized_to_what_the_column_stores():
    """agent_run.cost_usd is numeric(12,6). Quantizing here means the number the
    budget compared against is the number that gets stored."""
    price = cost_of(Usage(input_tokens=1), "claude-opus-5")
    assert price.as_tuple().exponent == -6


# -- the limits -------------------------------------------------------------


def test_the_wall_clock_limit_uses_the_injected_clock():
    clock = FakeClock()
    b = budget(scaled(preset_for("chat"), max_wall_ms=1_000), clock)

    clock.advance_ms(999)
    assert b.violated() is None
    clock.advance_ms(2)
    assert "wall clock" in (b.violated() or "")


def test_remaining_wall_time_counts_down_and_stops_at_zero():
    """The forward-looking figure, which exists because the checkpoint is between
    rounds and the model call is inside one.

    Clamped at zero rather than allowed to go negative: the caller passes it to a
    timeout, and a negative timeout either raises immediately or errors on the
    argument at the moment the run is already failing.
    """
    clock = FakeClock()
    b = budget(scaled(preset_for("chat"), max_wall_ms=1_000), clock)

    assert b.remaining_ms == 1_000
    clock.advance_ms(400)
    assert b.remaining_ms == 600
    clock.advance_ms(600)
    assert b.remaining_ms == 0
    clock.advance_ms(5_000)
    assert b.remaining_ms == 0
    assert "wall clock" in (b.violated() or "")


def test_the_budget_names_the_model_it_was_priced_against():
    """A message that has to say who we waited on needs this, and it is the model
    the turn opened with rather than whoever answered a given round -- `add` takes
    the responder precisely because a chain can degrade mid-turn."""
    assert budget(preset_for("chat")).model == "claude-opus-5"


def test_the_token_limit_counts_cached_reads_too():
    """The token limit bounds context growth, not spend. A prefix served entirely
    from cache is still a very large prompt; max_cost_usd is the limit that
    already knows it was cheap."""
    b = budget(scaled(preset_for("chat"), max_tokens_total=100))
    b.add(Usage(input_tokens=10, cache_read_input_tokens=95))
    assert "105 tokens" in (b.violated() or "")


def test_the_cost_limit_reports_both_numbers():
    """max_tokens_total is raised out of the way on purpose: a million output
    tokens also blows the 60k token limit, and the token check reports first. The
    limits are independent, so isolating one means lifting the others."""
    b = budget(
        scaled(
            preset_for("chat"),
            max_cost_usd=Decimal("0.01"),
            max_tokens_total=10_000_000,
        )
    )
    b.add(Usage(output_tokens=1_000_000))
    reason = b.violated() or ""
    assert "$25" in reason and "$0.01" in reason


def test_the_tool_call_limit_binds_at_the_cap_not_past_it():
    """The one asymmetric comparison. The other limits bound something already
    spent; this one bounds how many calls may still be made, and at the cap the
    answer is none -- so the turn ends without the model summarising the last
    result. That is the documented consequence of the checkpoint being at the top,
    and this test is what stops it becoming an accident."""
    b = budget(scaled(preset_for("chat"), max_tool_calls=2))
    b.add_tool_call()
    assert b.violated() is None
    b.add_tool_call()
    assert "2 tool calls" in (b.violated() or "")


def test_tokens_and_cost_are_booked_in_one_call():
    """Two methods would invite a caller that remembers tokens and forgets cost --
    and it is always cost that gets forgotten, because tokens are visible in the
    response and cost is not."""
    b = budget(preset_for("chat"))
    b.add(Usage(input_tokens=1_000, output_tokens=500))
    assert b.usage.billable_total == 1_500
    assert b.cost_usd > 0


def test_running_out_of_compactions_is_not_a_violation():
    """A turn that cannot compact again has spent nothing extra -- it has run out
    of ways to make the context fit. Reporting it as an overrun would send someone
    to look at the cost graph."""
    b = budget(scaled(preset_for("chat"), max_compactions=1))
    b.add_compaction()
    assert not b.can_compact()
    assert b.violated() is None


def test_the_reporting_order_is_fixed():
    """Every limit is equally final; only which one gets named is ordered. Wall
    clock first, because it is the one a person is waiting on."""
    clock = FakeClock()
    b = budget(
        scaled(preset_for("chat"), max_wall_ms=1, max_tokens_total=1, max_tool_calls=1),
        clock,
    )
    clock.advance_ms(5)
    b.add(Usage(input_tokens=99))
    b.add_tool_call()
    assert "wall clock" in (b.violated() or "")


# -- what gets stored -------------------------------------------------------


def test_the_snapshot_maps_onto_the_run_row_columns():
    b = budget(preset_for("chat"))
    b.add(Usage(input_tokens=10, output_tokens=20, cache_read_input_tokens=30))
    b.add(Usage(cache_creation_input_tokens=40))
    b.add_tool_call(2)

    snap = b.snapshot()
    assert snap["tokens_in"] == 10
    assert snap["tokens_out"] == 20
    # tokens_cached is one column and the provider reports two kinds; the sum is
    # the mapping, written down in exactly one place.
    assert snap["tokens_cached"] == 70
    assert snap["tool_call_count"] == 2
    assert isinstance(snap["cost_usd"], str), "decimals cross the jsonb boundary as strings"


def test_the_spec_serializes_its_cost_as_a_string():
    """A Decimal written as a JSON number comes back from json.loads as a float,
    and agent_run.budget is jsonb."""
    assert preset_for("chat").as_json()["max_cost_usd"] == "0.08"


# -- the provider chain, which every entry of has to be priced ------------------


def test_every_model_in_the_default_chain_is_priced(monkeypatch):
    """The shipped defaults, and only those -- a deployment is free to configure
    something else, which is why this is not the guard that matters. That one is
    below, in `Budget` itself.

    The environment is cleared first. Without it, pydantic-settings reads the
    developer's `.env` locally and the source defaults in CI, so the same test
    asserted different things on different machines and the one it asserted here
    was the one nobody was deploying.

    Resolved through the factory rather than read off `settings.model_chain`. Since
    `LLM_MODEL` became optional, that property answers `()` for a deployment that
    configures nothing -- which is correct, and it made this test iterate an empty
    list and pass having checked nothing. The non-emptiness assertion is there so
    it cannot go quietly vacuous a second time; `test_llm_factory` covers the same
    ground for every provider.

    Through `resolve` and not `models_for` since Unit 25, which is the same argument
    one step further along: `LLM_PROVIDER` became optional too, so a deployment that
    configures nothing has no provider name to pass either, and the trigger is what
    supplies it. `chat` is the trigger with a live driver.
    """
    from app.agent.llm.factory import resolve
    from app.settings import Settings

    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_MODELS", raising=False)
    settings = Settings(
        database_url="postgresql:///x", redis_url="redis:///0", _env_file=None
    )
    _provider, chain = resolve("chat", settings)

    assert chain, "a resolved chain is never empty, and an empty one checks nothing"
    unpriced = [model for model in chain if model not in PRICING]
    assert not unpriced, f"no price for {unpriced}"


def test_a_budget_refuses_an_unpriced_model_before_anything_is_spent():
    """`UnknownModelError` says "the run does not start", and until Unit 6e that
    was not true: the lookup first happened in `add`, after a real call had been
    made and outside the loop's only try block, so the run had already been
    charged and the `agent_run` row was left open with a NULL outcome."""
    with pytest.raises(UnknownModelError):
        Budget(preset_for("chat"), "some-model-we-have-not-priced")


def test_a_budget_refuses_an_unpriced_fallback_too():
    """The same hole, one step along the chain. Pricing only the model the turn
    opens with let a misconfigured fallback pass startup and fail later -- after a
    429, after a paid call, in the one place `core` cannot catch it. This is the
    check that covers a chain nobody has hard-coded."""
    with pytest.raises(UnknownModelError, match="gemini-2.5-flash"):
        Budget(preset_for("chat"), "gemini-3.7-flash", fallbacks=["gemini-2.5-flash"])


def test_a_response_naming_an_unpriced_model_does_not_kill_the_turn():
    """The configured chain is verified at construction, so an unpriced name
    reaching `add` can only be the provider echoing something we never asked for.
    Ending the turn there would spend the answer the user is waiting on to settle
    an accounting question, from a call the loop makes outside its only try."""
    budget = Budget(preset_for("chat"), "gemini-3.7-flash")

    budget.add(Usage(input_tokens=1_000_000), "gemini-3.7-flash-preview-09-2025")

    assert budget.cost_usd == PRICING["gemini-3.7-flash"].input_per_mtok


def test_a_fallback_response_is_priced_at_the_model_that_answered():
    """A client with a rate-limit chain can degrade mid-turn. Pricing the cheaper
    model's tokens at the expensive model's rate records a number that was never
    true, and a free tier is exactly when nobody notices."""
    budget = Budget(preset_for("chat"), "gemini-3.7-flash", clock=FakeClock())
    tokens = Usage(input_tokens=1_000_000, output_tokens=0)

    budget.add(tokens, "gemini-3.5-flash-lite")

    assert budget.cost_usd == Decimal("0.300000"), "the lite model's input price"
