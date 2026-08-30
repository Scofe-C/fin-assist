"""What one agent turn is allowed to spend, and the accounting that enforces it.

Five independent limits, all of them recorded on `agent_run.budget` so a run can
explain after the fact why it stopped. Five rather than one because they fail for
different reasons and a single number cannot express any of them: a run can be
cheap and slow, or fast and stuck in a two-tool loop, or well inside every token
limit and still have called twenty tools.

## The checkpoint belongs at the top of the loop

`violated()` is asked before each model call, never after tool execution. The
consequence is the point: whatever the budget says, there has already been a
complete model response, so the turn can return something a person can read
instead of an exception. Checking after the tools run would discover the overrun
at exactly the moment there is nothing to show for it.

One honest consequence of that placement, which is a design choice and not an
oversight: when `max_tool_calls` is what runs out, the turn ends **before** the
model gets to summarise the last tool result. The user is told the analysis is
incomplete and gets the partial answer. The alternative -- one extra model call
with the tool list stripped so it has to answer in prose -- would change the tool
list mid-thread, and Block 04's first hard context constraint forbids exactly
that, because it invalidates the whole cached prefix. So the cap is set where
hitting it is rare (10 for chat) rather than made softer.

## Zero I/O

Nothing here reads a clock it was not handed, opens a connection, or imports
anything from `store`. It is pure so that every limit is unit-testable without a
model, a database, or real elapsed time -- which is what makes replay regime A
able to assert budget enforcement deterministically.

A logger is the one exception and does not weaken any of that: it takes no
input, changes no result, and `tools/registry.py` -- equally free of I/O --
already carries one. It is here for a single case, and that case is one where
saying nothing would be the worse failure. See `Budget.add`.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from app.logging_setup import get_logger

log = get_logger(__name__)


# Per-million-token list prices. Declared here rather than read from a config
# file because a wrong number is a silently wrong cost, and a value in source is
# reviewed. Cache reads and writes are multipliers on the input price, which is
# how the provider bills them.
#
# These are list prices for accounting, not a contract: what an organisation
# actually pays can be lower. `agent_run.cost_usd` is therefore an upper bound on
# the real spend, and the budget is enforced against the upper bound -- the safe
# direction, since the alternative is a cap that quietly lets more through than
# it says.
@dataclass(frozen=True, slots=True)
class Pricing:
    input_per_mtok: Decimal
    output_per_mtok: Decimal
    cache_write_multiplier: Decimal = Decimal("1.25")
    cache_read_multiplier: Decimal = Decimal("0.1")
    # Some providers publish an absolute cached-input price instead of a ratio of
    # the input price, and DeepSeek's is not a round fraction: 0.014 against 0.44
    # is 7/220, a repeating decimal. Writing that as a multiplier would put a
    # number on no price list into the one table whose job is to be reviewable, so
    # the published price goes in as itself and takes precedence.
    #
    # None means "derive it from the multiplier", which is what Anthropic and
    # Gemini bill, and leaves every existing entry unchanged.
    cache_read_per_mtok: Decimal | None = None

    @property
    def cache_read_price(self) -> Decimal:
        """What one million cached input tokens cost."""
        if self.cache_read_per_mtok is not None:
            return self.cache_read_per_mtok
        return self.input_per_mtok * self.cache_read_multiplier


PRICING: dict[str, Pricing] = {
    "claude-opus-5": Pricing(Decimal("5"), Decimal("25")),
    "claude-sonnet-5": Pricing(Decimal("3"), Decimal("15")),
    "claude-haiku-4-5": Pricing(Decimal("1"), Decimal("5")),
    # List price, not zero, even though the tier these run on today is free of
    # charge. A zero entry would make `max_cost_usd` a limit that can never trip
    # and every recorded cost a flat lie, so the first expensive month would
    # arrive with no graph to explain it. What the free tier changes is the bill,
    # not what the work is worth.
    #
    # Gemini charges nothing to write an implicit cache -- there is no cache
    # creation to bill -- so the write multiplier is 1 rather than Anthropic's
    # 1.25. The read multiplier is 0.1, which is what the published cached-input
    # prices already work out to for all three.
    # The 2.5 family is deliberately absent. It is still listed by
    # `GET /v1beta/models` and still documented as stable, but generating with it
    # answers 404 "no longer available to new users" -- found by running it, not
    # by reading anything. Pricing a model this project cannot call would put a
    # row in the one table whose job is to refuse a model we cannot account for.
    "gemini-3.7-flash": Pricing(Decimal("0.75"), Decimal("3.75"), Decimal("1")),
    "gemini-3.5-flash": Pricing(Decimal("1.50"), Decimal("9.00"), Decimal("1")),
    "gemini-3.5-flash-lite": Pricing(Decimal("0.30"), Decimal("2.50"), Decimal("1")),
    # DeepSeek charges double during two windows of the day (01:00-04:00 and
    # 06:00-10:00 UTC). These are the **peak** numbers, which is this module's own
    # rule applied rather than a preference: cost here is "an upper bound on the
    # real spend, and the budget is enforced against the upper bound". Off-peak
    # prices are exactly half of each of these.
    #
    # Do not make these time-dependent. It would put a wall clock inside
    # `cost_of`, which is pure, and it would make a replayed run cost a different
    # amount than the run it replays -- so two identical transcripts would
    # disagree about what they cost, which is the one thing a cost column must not
    # do.
    #
    # The cached-input price is published as an absolute figure rather than a
    # fraction, so it is recorded as one. The cache is automatic and writing it is
    # free, hence a write multiplier of 1, as with Gemini's implicit cache.
    "deepseek-v4-flash": Pricing(
        Decimal("0.44"),
        Decimal("1.32"),
        Decimal("1"),
        cache_read_per_mtok=Decimal("0.014"),
    ),
    "deepseek-v4-pro": Pricing(
        Decimal("1.32"),
        Decimal("3.96"),
        Decimal("1"),
        cache_read_per_mtok=Decimal("0.044"),
    ),
    # The local models, and these really are zero.
    #
    # That looks like the mistake the Gemini comment above refuses, and it is the
    # opposite of it. A free *tier* is a discount on a priced service: the work has
    # a list price, somebody may start paying it next month, and writing zero would
    # leave that month with no graph to explain it. A model running on this machine
    # has no list price at all. There is no bill that can arrive, no tier to be
    # promoted out of, and no published figure to be an upper bound on -- the real
    # cost is electricity and a card that is already bought, and neither is a
    # per-token number this table could carry honestly. An imputed one would be a
    # number on no price list in the one table whose job is to be reviewable.
    #
    # **The consequence has to be said out loud: for this provider `max_cost_usd`
    # is not a limit.** `violated()` compares a cost that is always zero against a
    # ceiling, so it can never trip, and the other four in `BudgetSpec` carry the
    # whole budget. On a local model the binding one is `max_wall_ms` -- a cold
    # model load measured at 12.6s (8B) and 33.5s (7B) against chat's 45,000ms --
    # and `max_tokens_total` is the one that still bounds context growth, which is
    # what it was for anyway.
    #
    # Priced entries rather than no entries, because `cost_of` raises
    # `UnknownModelError` on a model it cannot price and `Budget` prices the whole
    # fallback chain before the run opens. A missing row here is a provider that
    # cannot start.
    "qwen2.5:7b": Pricing(Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")),
    "qwen3:8b": Pricing(Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")),
    "qwen3:14b": Pricing(Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")),
    "qwen3.5:4b": Pricing(Decimal("0"), Decimal("0"), Decimal("0"), Decimal("0")),
}

_PER_MTOK = Decimal(1_000_000)

# `agent_run.cost_usd` is numeric(12,6). Quantizing here rather than letting the
# driver do it keeps one definition of "how precise is a cost", and keeps the
# number the budget compared against identical to the number that gets stored.
_COST_PLACES = Decimal("0.000001")


class UnknownModelError(KeyError):
    """No price for this model.

    Louder than defaulting to zero, which would make every budget check pass and
    every recorded cost a lie. A model we cannot price is a model we cannot run
    inside a cost limit, so the run does not start.
    """


@dataclass(frozen=True, slots=True)
class Usage:
    """One model response's token counts, named as the provider names them.

    Deliberately not renamed on the way in. These four fields are what the API
    returns, and `agent_run` stores three of them -- `tokens_in`, `tokens_out`,
    `tokens_cached`. Keeping the provider's names until the store boundary means
    there is exactly one place where the mapping is written down, instead of a
    rename here and a second, possibly different, rename there.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    @property
    def billable_total(self) -> int:
        """Every token this response touched.

        Cached reads count. They are cheaper, not free, and the token limit
        exists to bound context growth rather than spend -- a turn whose prefix is
        entirely cache hits is still a turn carrying a very large prompt, and
        `max_cost_usd` is the limit that already knows they were cheap.
        """
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_input_tokens
            + self.cache_read_input_tokens
        )


def cost_of(usage: Usage, model: str) -> Decimal:
    """List-price cost of one response, quantized to what the column stores.

    Decimal throughout: this is money, and the no-float gate applies to the agent
    layer exactly as it does everywhere else.
    """
    try:
        price = PRICING[model]
    except KeyError as exc:
        raise UnknownModelError(f"no pricing for model {model!r}; refusing to guess") from exc

    uncached_in = Decimal(usage.input_tokens) * price.input_per_mtok
    written = (
        Decimal(usage.cache_creation_input_tokens)
        * price.input_per_mtok
        * price.cache_write_multiplier
    )
    read = Decimal(usage.cache_read_input_tokens) * price.cache_read_price
    out = Decimal(usage.output_tokens) * price.output_per_mtok
    return ((uncached_in + written + read + out) / _PER_MTOK).quantize(_COST_PLACES)


@dataclass(frozen=True, slots=True)
class BudgetSpec:
    """The five limits. Stored verbatim on `agent_run.budget`."""

    max_tool_calls: int
    max_tokens_total: int
    max_cost_usd: Decimal
    max_wall_ms: int
    max_compactions: int

    def as_json(self) -> dict[str, object]:
        """For `agent_run.budget`. Cost is a string, like every other decimal
        crossing a JSON boundary -- a Decimal written as a JSON number comes back
        from `json.loads` as a float."""
        return {
            "max_tool_calls": self.max_tool_calls,
            "max_tokens_total": self.max_tokens_total,
            "max_cost_usd": format(self.max_cost_usd.normalize(), "f"),
            "max_wall_ms": self.max_wall_ms,
            "max_compactions": self.max_compactions,
        }


# Per trigger, from Block 04 section 3. `agent_run.trigger` has a CHECK for
# exactly these four values, so this table is total by construction.
#
# chat's max_tool_calls is 10 and not 8 for a stated reason: `load_skill` is a
# meta-operation, not a data fetch, and letting it eat the fetch budget would
# make a turn that reads one skill and then answers indistinguishable from one
# that read eight instruments.
PRESETS: dict[str, BudgetSpec] = {
    # `max_cost_usd` moved from 0.05 to 0.08 in Unit 31, measured rather than
    # estimated: an analytical question that loads a skill and then makes three data
    # calls cost $0.0518 and $0.0567 on two real turns, so the ceiling was ending
    # every such turn as `budget_exceeded`. The number matters beyond the label,
    # because `can_afford_round_trip` reads the same budget: at 0.05 the **correction
    # retry** was unaffordable, so a verification failure could not be repaired and
    # the two failures arrived together looking like one.
    "chat": BudgetSpec(
        max_tool_calls=10,
        max_tokens_total=60_000,
        max_cost_usd=Decimal("0.08"),
        max_wall_ms=45_000,
        max_compactions=2,
    ),
    "report": BudgetSpec(
        max_tool_calls=20,
        max_tokens_total=120_000,
        max_cost_usd=Decimal("0.20"),
        max_wall_ms=180_000,
        max_compactions=1,
    ),
    # Block 07 section 1.6 specifies zero tool calls, and zero is the one value
    # this field cannot hold: `violated()` trips on `tool_calls >= max_tool_calls`,
    # so a spec of 0 is already violated at the loop's first checkpoint and the
    # turn would end `budget_exceeded` without ever calling the model.
    #
    # 1 is how "no tool calls" is written here, and it is exact rather than a
    # rounding-up. `violated()` is `0 >= 1`, false, so the loop opens; and
    # `can_afford_round_trip()` is `0 + 1 < 1`, false, so no tool call and no
    # correction retry is affordable. Measured, not reasoned about, and pinned by
    # a test -- 1 looks like a number somebody would tidy.
    #
    # No retry is the intended behaviour and not a side effect. Block 07 section
    # 1.6 says a paragraph that fails verification is omitted, so unlike chat
    # there is nothing to feed back: the mail is already sendable and a second
    # attempt spends the window it has left.
    #
    # 15,000ms against the outbox's 20-second window, leaving five seconds for
    # the runner to pick the job up. Measured at 3,935ms on a real turn, so the
    # window is the binding constraint and this ceiling is headroom.
    #
    # The cost ceiling is measured too, and the first guess was wrong in the
    # direction that hides itself. $0.005 looked generous for three sentences;
    # one real turn cost $0.007068, because `gemini-3.5-flash` bills 701 output
    # tokens at $9/Mtok for a paragraph of about forty words -- reasoning tokens,
    # the same asymmetry `factory.TRIGGER_PROVIDERS` records for DeepSeek.
    #
    # It passed anyway, and that is the part worth writing down: the cost check
    # runs at the *next* round's checkpoint, and a one-round turn has none. So a
    # ceiling below the typical single-round cost is not a limit that bites, it
    # is a limit that fires only on a second round -- reporting `budget_exceeded`
    # for a cost the first round already exceeded silently. $0.02 is above a
    # measured round with room for a longer one, and still under half of chat's.
    "alert_enrich": BudgetSpec(
        max_tool_calls=1,
        max_tokens_total=8_000,
        max_cost_usd=Decimal("0.02"),
        max_wall_ms=15_000,
        max_compactions=0,
    ),
    # Zero compactions on purpose. An eval that compacts is an eval measuring a
    # different context assembly from the one it was recorded against, which
    # makes the comparison meaningless rather than merely noisy.
    "eval": BudgetSpec(
        max_tool_calls=10,
        max_tokens_total=60_000,
        max_cost_usd=Decimal("0.05"),
        max_wall_ms=45_000,
        max_compactions=0,
    ),
}


def preset_for(trigger: str) -> BudgetSpec:
    try:
        return PRESETS[trigger]
    except KeyError as exc:
        raise KeyError(f"no budget preset for trigger {trigger!r}") from exc


class Budget:
    """Running totals for one turn, and the one question the loop asks them.

    Mutable, unlike almost everything else in this codebase, because it is the
    turn's accumulator and threading a new frozen copy through every call site
    would obscure the loop rather than clarify it. It never leaves one
    `run_turn`.
    """

    def __init__(
        self,
        spec: BudgetSpec,
        model: str,
        *,
        fallbacks: Sequence[str] = (),
        clock: Callable[[], int] = time.monotonic_ns,
    ) -> None:
        # A monotonic clock, and injected. Monotonic because wall-clock time can
        # step backwards over an NTP correction and turn an elapsed time
        # negative; injected because a test asserting the wall-clock limit
        # should not have to actually wait 45 seconds.
        self._spec = spec
        self._model = model
        self._clock = clock
        # Priced now, not on the first response. `UnknownModelError` says "a model
        # we cannot price is a model we cannot run inside a cost limit, so the run
        # does not start" -- and until this line that was not true: the lookup
        # first happened in `add`, which `core` calls *after* the model has
        # answered and outside the only try block, so an unpriced model burned a
        # real call, escaped a function documented never to raise, and left
        # `agent_run` open with a NULL outcome. `core` constructs the budget
        # before `begin_run`, so failing here costs nothing and orphans nothing.
        #
        # **The whole chain, not just the model the turn opens with.** Pricing
        # only the primary left the same hole one step further along: a client
        # with a rate-limit fallback can degrade mid-turn, so an unpriced
        # *fallback* passed startup, waited for a 429, and then failed in exactly
        # the place this line exists to move away from. The chain is configuration
        # and it is all knowable now, so all of it is checked now.
        for candidate in (model, *fallbacks):
            cost_of(Usage(), candidate)
        self._started_ns = clock()
        self.usage = Usage()
        self.cost_usd = Decimal(0)
        self.tool_calls = 0
        self.compactions = 0

    @property
    def spec(self) -> BudgetSpec:
        return self._spec

    @property
    def model(self) -> str:
        """The model the turn opened with, for a message that has to name someone.

        The one the budget was priced against, which is not necessarily the one
        that answered a given round -- `add` takes the responder precisely because
        a client with a fallback chain can degrade mid-turn. A caller reporting
        which model it *waited* on wants this one.
        """
        return self._model

    @property
    def elapsed_ms(self) -> int:
        return (self._clock() - self._started_ns) // 1_000_000

    @property
    def remaining_ms(self) -> int:
        """Wall time left before `violated()` would report the clock. Never negative.

        `elapsed_ms` says how much has gone and every other limit here bounds a
        quantity already consumed, so this is the one figure that looks forward --
        and it exists because a limit checked only *between* rounds cannot stop the
        round it is inside. The 45s chat budget was checked at the top of the loop
        while one model request was allowed 60 seconds of read on its own, so a slow
        provider ran 60,156ms against a 45,000ms limit and the HTTP timeout, not the
        budget, decided when the turn ended.

        Clamped at zero rather than allowed to go negative, because the caller
        passes it to a timeout: a negative timeout is either an immediate raise or,
        worse, an argument error at the very moment the run is already failing.
        Zero is still a refusal -- `violated()` has reported the clock by then -- but
        it is one the deadline path can express.
        """
        return max(0, self._spec.max_wall_ms - self.elapsed_ms)

    def add(self, usage: Usage, model: str | None = None) -> None:
        """Record one model response. Tokens and cost are booked together.

        Booking them in one call is what stops the two from disagreeing: two
        methods invite a caller that remembers one and forgets the other, and the
        forgotten one is always cost, because tokens are visible in the response
        and cost is not.

        `model` names whoever actually answered, defaulting to the one the turn
        started with. It exists because a client with a rate-limit fallback chain
        can degrade mid-turn, and pricing a cheaper model's tokens at the
        expensive model's rate is a recorded number that was never true. Free
        tiers are exactly when this goes unnoticed, which is why it is here before
        it starts mattering.

        ## It does not raise, and the constructor is why it can afford not to

        Every model that may answer is priced at construction, so a name arriving
        here that has no price is not a misconfiguration -- that was already
        refused before the run opened. It can only be the provider echoing back
        something we never asked for, a resolved or versioned id being the obvious
        candidate. Raising on that would end a turn the user is waiting on, from a
        function the loop calls outside its only try block, after the call has
        already been paid for -- trading the answer for an accounting question.

        So it prices at the configured model and says so in the log, loudly enough
        to find. What the number is *not* is invented: the id that actually
        answered is recorded on `agent_run.llm_trace` either way, so the log line
        and the trace together say exactly which price was applied to whose
        tokens. Note the substitution is not a bound in either direction -- the
        3.5 fallback costs more per token than the 3.7 primary, not less -- which
        is why this is a logged approximation and not a comfortable one.
        """
        self.usage = Usage(
            input_tokens=self.usage.input_tokens + usage.input_tokens,
            output_tokens=self.usage.output_tokens + usage.output_tokens,
            cache_creation_input_tokens=(
                self.usage.cache_creation_input_tokens + usage.cache_creation_input_tokens
            ),
            cache_read_input_tokens=(
                self.usage.cache_read_input_tokens + usage.cache_read_input_tokens
            ),
        )
        priced = model or self._model
        if priced not in PRICING:
            log.warning(
                "no price for the model that answered; charging the configured one",
                extra={"answered": priced, "priced_as": self._model},
            )
            priced = self._model
        self.cost_usd += cost_of(usage, priced)

    def add_tool_call(self, count: int = 1) -> None:
        self.tool_calls += count

    def add_compaction(self) -> None:
        self.compactions += 1

    def can_afford_round_trip(self) -> bool:
        """Room for one more charged call *and* the model turn that follows it.

        Asked before the verification repair, and the strictness is the point.
        `violated()` trips on `tool_calls >= max_tool_calls`, so spending the
        last slot leaves the budget already violated at the next checkpoint --
        the repair is charged, the model is never asked, and the turn ends as
        `budget_exceeded`. That reports a tuning problem when what actually
        happened was a verification failure, and those go to different people.

        Not folded into `violated()`: having no room for a *further* round trip
        is not an overrun, exactly as `can_compact()` is not.
        """
        return self.tool_calls + 1 < self._spec.max_tool_calls

    def can_compact(self) -> bool:
        """Whether another compaction is allowed.

        Asked separately from `violated()` because running out of compactions is
        not an overrun: the turn has spent nothing extra, it has simply run out of
        ways to make the context fit. The hard ceiling exists because a
        compaction loop is a real, observed failure -- a harness that compacts,
        finds the context still too large, and compacts again forever.
        """
        return self.compactions < self._spec.max_compactions

    def violated(self) -> str | None:
        """The first limit exceeded, as a sentence, or None.

        A string rather than an enum because it goes straight into
        `agent_run.error` and into what the user is told, and "the numbers as
        they stood when we stopped" is the whole diagnostic value. An enum member
        would need every call site to re-render the numbers.

        Order is fixed and deliberate: wall clock first because it is the one a
        person is waiting on, then the two spend limits, then the tool count.
        Only the order of *reporting* is fixed -- any of them being over is
        equally final.
        """
        if self.elapsed_ms > self._spec.max_wall_ms:
            return f"wall clock {self.elapsed_ms}ms over the {self._spec.max_wall_ms}ms limit"

        total = self.usage.billable_total
        if total > self._spec.max_tokens_total:
            return f"{total} tokens over the {self._spec.max_tokens_total} limit"

        if self.cost_usd > self._spec.max_cost_usd:
            return (
                f"cost ${format(self.cost_usd.normalize(), 'f')} over the "
                f"${format(self._spec.max_cost_usd.normalize(), 'f')} limit"
            )

        if self.tool_calls >= self._spec.max_tool_calls:
            # `>=`, not `>`, and this is the one asymmetric comparison here. The
            # others bound a quantity already consumed; this one bounds how many
            # calls may still be made, and at the cap the answer is none. See the
            # module docstring for what that costs.
            return f"{self.tool_calls} tool calls reached the {self._spec.max_tool_calls} limit"

        return None

    def snapshot(self) -> dict[str, object]:
        """What the run row records about spend. Decimals as strings."""
        return {
            "tokens_in": self.usage.input_tokens,
            "tokens_out": self.usage.output_tokens,
            "tokens_cached": (
                self.usage.cache_read_input_tokens + self.usage.cache_creation_input_tokens
            ),
            "cost_usd": format(self.cost_usd.normalize(), "f"),
            "tool_call_count": self.tool_calls,
            "wall_ms": self.elapsed_ms,
        }


def scaled(spec: BudgetSpec, **overrides: object) -> BudgetSpec:
    """A preset with named fields replaced. For tests and for one-off runs."""
    return replace(spec, **overrides)  # type: ignore[arg-type]
