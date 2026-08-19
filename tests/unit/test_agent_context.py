"""Context assembly, and the cache discipline that dictates its order.

Caching is a prefix match: one changed byte invalidates everything after it. Every
test here is really the same assertion from a different angle -- that the parts
which must not change do not, and that the parts which do change sit after the
breakpoint.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.agent.context import (
    MARKET_CLOCK_EXCHANGES,
    EnvironmentContext,
    Preferences,
    ThreadContext,
    build_context,
    for_provider,
    market_clock_status,
)

NOW = datetime(2026, 8, 14, 13, 55, 30, tzinfo=UTC)


def env(**kw) -> EnvironmentContext:
    base = {"now": NOW, "base_currency": "USD", "timezone": "America/New_York"}
    base.update(kw)
    return EnvironmentContext(**base)


def thread(**kw) -> ThreadContext:
    base = {
        "system_prompt": "You are a portfolio assistant.",
        "prompt_version": "chat@1",
        "toolset_version": "1",
        "tool_definitions": [{"name": "get_quote", "description": "d", "input_schema": {}}],
        "environment": env(),
    }
    base.update(kw)
    return ThreadContext(**base)


# -- the cache breakpoint ---------------------------------------------------


def test_the_breakpoint_sits_on_the_last_stable_block():
    """One marker, on the last system block. The provider renders tools before
    system, so this one breakpoint caches both -- there is no separate tools
    breakpoint to place, and adding one would spend one of the four available for
    nothing."""
    prompt = build_context(thread())
    marked = [i for i, b in enumerate(prompt.system) if "cache_control" in b]

    assert len(marked) == 1
    volatile_from = min(
        (i for i, b in enumerate(prompt.system) if b.get("_volatile")),
        default=len(prompt.system),
    )
    assert marked[0] == volatile_from - 1, "the breakpoint must be the last stable block"


def test_the_environment_block_sits_after_the_breakpoint():
    """It carries the clock, so it changes every request. Ahead of the breakpoint
    it would invalidate the entire prefix on every turn."""
    prompt = build_context(thread())
    breakpoint_at = next(i for i, b in enumerate(prompt.system) if "cache_control" in b)
    env_at = next(i for i, b in enumerate(prompt.system) if "Environment:" in b["text"])
    assert env_at > breakpoint_at


def test_a_compaction_summary_lands_after_the_breakpoint_too():
    """A summary changes only when compaction runs, but putting it before the
    breakpoint would mean every compaction invalidated the core prompt as well as
    the history it replaced."""
    prompt = build_context(thread(compaction_summary="Earlier: the user asked about BTC."))
    breakpoint_at = next(i for i, b in enumerate(prompt.system) if "cache_control" in b)
    summary_at = next(i for i, b in enumerate(prompt.system) if "Earlier:" in b["text"])
    assert summary_at > breakpoint_at


# -- the minute-precision clock ---------------------------------------------


def test_the_environment_clock_is_minute_precision():
    """The easiest cache killer to miss, because nothing about a timestamp looks
    like a cache decision. Seconds would make every request's prefix unique."""
    rendered = env(now=NOW).render()
    assert "2026-08-14T13:55Z" in rendered
    assert ":30" not in rendered


def test_two_requests_in_the_same_minute_produce_the_same_environment_block():
    early = env(now=datetime(2026, 8, 14, 13, 55, 1, tzinfo=UTC)).render()
    late = env(now=datetime(2026, 8, 14, 13, 55, 59, tzinfo=UTC)).render()
    assert early == late


def test_the_next_minute_does_change_it():
    """Not a bug: the model has to know roughly when now is. Minute granularity is
    the trade -- one invalidation a minute rather than one a request."""
    assert env(now=NOW).render() != env(
        now=datetime(2026, 8, 14, 13, 56, tzinfo=UTC)
    ).render()


# -- the stable prefix ------------------------------------------------------


def test_the_prefix_survives_a_new_user_message():
    """The growing region grows; the prefix does not move."""
    first = build_context(thread(user_message="how is BTC")).prefix_fingerprint()
    second = build_context(
        thread(user_message="and AAPL?", history=({"role": "user", "content": "how is BTC"},))
    ).prefix_fingerprint()
    assert first == second


def test_the_prefix_survives_the_clock_advancing():
    a = build_context(thread()).prefix_fingerprint()
    b = build_context(thread(environment=env(now=datetime(2026, 9, 1, tzinfo=UTC))))
    assert a == b.prefix_fingerprint()


def test_adding_a_tool_changes_the_prefix():
    """Which is exactly why the tool list is frozen for a thread. Tools render at
    position zero, so this does not cost one message -- it costs the whole prefix,
    on every remaining turn."""
    one = build_context(thread()).prefix_fingerprint()
    two = build_context(
        thread(
            tool_definitions=[
                {"name": "get_quote", "description": "d", "input_schema": {}},
                {"name": "get_alert_status", "description": "d", "input_schema": {}},
            ]
        )
    ).prefix_fingerprint()
    assert one != two


def test_a_changed_preference_changes_the_prefix():
    """The reason preferences are a frozen snapshot rather than a live read. A
    mid-thread change would rebuild the prefix; the snapshot defers it to the next
    thread, and the UI says so."""
    a = build_context(thread(preferences=Preferences({"risk": "moderate"})))
    b = build_context(thread(preferences=Preferences({"risk": "conservative"})))
    assert a.prefix_fingerprint() != b.prefix_fingerprint()


# -- preferences ------------------------------------------------------------


def test_a_default_is_never_described_as_the_users_preference():
    """A preference with source='default' and no seen_at is not a user preference.
    The rule is enforced by carrying provenance in the data rather than by asking
    the prompt to remember it."""
    rendered = Preferences(
        {"risk": {"value": "moderate", "source": "default", "seen_at": None}}
    ).render()
    assert "system default, never confirmed by the user" in (rendered or "")
    assert "stated by the user" not in (rendered or "")


def test_a_stated_preference_says_so():
    rendered = Preferences(
        {"risk": {"value": "conservative", "source": "stated", "seen_at": "2026-08-01"}}
    ).render()
    assert "stated by the user" in (rendered or "")


def test_preferences_render_in_sorted_order():
    """Dict insertion order would make the prefix depend on how the snapshot was
    built, which differs between processes reading the same row."""
    rendered = Preferences({"z": 1, "a": 2}).render() or ""
    assert rendered.index("- a:") < rendered.index("- z:")


def test_no_preferences_adds_no_block():
    assert Preferences({}).render() is None


# -- skills, which do not exist yet -----------------------------------------


def test_the_skill_segments_are_empty_but_the_slots_exist():
    """Left as explicit empty segments rather than omitted, so the day skills land
    they slot into a place that already exists and the prefix layout does not shift
    underneath every recorded trace."""
    plain = build_context(thread())
    withskills = build_context(
        thread(always_skills=("Always: prefer explicit uncertainty.",), skill_index=("a: x",))
    )
    assert len(withskills.system) == len(plain.system) + 2


# -- what actually gets sent ------------------------------------------------


def test_internal_markers_never_reach_the_provider():
    request = for_provider(build_context(thread()))
    assert all("_volatile" not in block for block in request["system"])
    assert any("cache_control" in block for block in request["system"])


def test_holdings_are_not_in_the_prompt_because_nothing_puts_them_there():
    """Two independent arguments land on the same answer, which is a good sign:
    caching (holdings change every minute, so a prefix holding them always misses)
    and correctness (a number must come from a tool return, not from prompt text).
    ThreadContext has no field for them -- the constraint is structural, not a
    rule someone has to remember."""
    assert not any(
        "holding" in f or "position" in f for f in ThreadContext.__dataclass_fields__
    )


# -- the market session line -------------------------------------------------


def test_the_session_line_answers_open_and_closed_for_the_right_venues():
    """Two instants twelve hours apart, and the venues swap over.

    A line that said the same thing at both would be a line nobody had wired to a
    clock, which is exactly what it was until this unit -- a constant reading
    "market_clock is not implemented".
    """
    new_york_afternoon = datetime(2026, 8, 18, 15, 0, tzinfo=UTC)
    shanghai_morning = datetime(2026, 8, 18, 2, 0, tzinfo=UTC)

    assert "XNYS open" in market_clock_status(new_york_afternoon)
    assert "XSHG closed" in market_clock_status(new_york_afternoon)
    assert "XNYS closed" in market_clock_status(shanghai_morning)
    assert "XSHG open" in market_clock_status(shanghai_morning)


def test_the_lunch_break_reads_as_closed():
    """04:00Z is between Shanghai's two sessions. `session_containing` answers
    None there, and the line has to report that as shut rather than as a venue it
    could not ask about."""
    assert "XSHG closed" in market_clock_status(datetime(2026, 8, 18, 4, 0, tzinfo=UTC))


def test_a_venue_past_the_capture_horizon_says_so_instead_of_saying_closed():
    """The one that matters, and the reason `valid_through` is loud.

    Shanghai's capture stops at 2026-12-31 while the US calendars run to
    2027-08-19. On a 2027 date the honest answer is "we cannot say", and reporting
    it as `closed` would put a confident falsehood in front of the model -- the
    missing-is-not-zero rule, on the one surface a person reads.
    """
    line = market_clock_status(datetime(2027, 3, 1, 15, 0, tzinfo=UTC))
    assert "XSHG unknown (beyond_valid_through)" in line
    assert "XSHG closed" not in line
    assert "XNYS open" in line, "the US horizon reaches further, so it still answers"


def test_the_default_is_a_refusal_rather_than_a_session():
    """Every caller that omits the field -- which is every test but this one --
    must get "we did not look", not a fabricated market state."""
    assert "unknown" in EnvironmentContext(
        now=NOW, base_currency="USD", timezone="America/New_York"
    ).market_clock


def test_the_venue_list_is_fixed_and_never_derived_from_a_portfolio():
    """Holdings never enter the prompt, and "which exchanges this user trades" is
    a holding described. The list is a module constant taking no user input, and
    the line names every member of it and nothing else."""
    line = market_clock_status(NOW)
    for exchange in MARKET_CLOCK_EXCHANGES:
        assert exchange in line
    assert len(line.split(", ")) == len(MARKET_CLOCK_EXCHANGES)
