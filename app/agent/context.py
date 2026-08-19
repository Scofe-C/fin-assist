"""Prompt assembly, in the one order that lets the prefix cache work.

Nine segments, fixed. The ordering is not stylistic: the provider renders `tools`,
then `system`, then `messages`, and caching is a prefix match -- one changed byte
invalidates everything after it. So the segments are arranged by how often they
change, most stable first, and the cache breakpoint goes at the boundary.

    ---------------- stable prefix: never changes within a thread ---------------
    [1] system     core instructions                        prompt_version
    [2] system     `always` skills, in full                 skillset_version
    [3] system     `on_demand` skill routing index          skillset_version
    [4] tools      definitions, sorted                      toolset_version
    [5] system     preference snapshot                      frozen at thread start
    ---------------- semi-stable ----------------------------------------------
    [6] system     compaction summary, if any
    ---------------- growing: append only ------------------------------------
    [7] developer  environment context (minute precision)
    [8] messages   prior turns
    [9] messages   the current message

## Four constraints, each with a failure behind it

**The tool list is frozen for the thread.** A new tool takes effect on new threads
only. Tools render at position zero, so adding one mid-conversation does not cost
one message -- it costs the entire prefix, on every remaining turn of a
conversation that may run for dozens.

**Holdings never enter the prompt.** Two independent arguments land on the same
answer, which is a good sign: caching (holdings change every minute, so a prefix
containing them is a guaranteed miss) and correctness (a number must come from a
tool return value, not from prompt text a later reader cannot trace). They are
reachable only through a tool.

**Preferences are an immutable snapshot, not an appended notice.** A user who
changes a preference mid-thread does not see it take effect until the next thread,
and the UI says so. The appended alternative writes `moderate` into the prefix and
`-> conservative` at the end, leaving the model to adjudicate a contradiction --
which is precisely the kind of conflict that costs real capability before any work
begins. Preferences change perhaps monthly; paying a per-turn cost for a monthly
event is the wrong trade. Storing the snapshot also makes replay exact: the
preferences a replayed run sees are the ones the recorded run saw.

**`environment_context` carries the time to the minute, not the second.** A
second-level timestamp makes every request's prefix unique. It is the easiest
cache killer to miss, because nothing about it looks like a cache decision.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.domain import market_clock

# The system prompt's target size. Block 04 argues the case at length and it is
# worth restating in one line: an unnecessary instruction is not free and not
# neutral, it is a conflict the model has to adjudicate before starting. The hard
# rules do not live here -- they live in the structure (tool returns are strings,
# every result carries `as_of`, evals assert the forbidden phrasings), where they
# cannot be ignored and can be tested.
SYSTEM_PROMPT_TOKEN_TARGET = 1500

# Minute precision. See the module docstring.
_ENV_TIME_FORMAT = "%Y-%m-%dT%H:%MZ"


@dataclass(frozen=True, slots=True)
class Preferences:
    """The snapshot taken when the thread opened.

    `source` travels with each value because a default is not a preference. A
    preference with `source='default'` and no `seen_at` must not be described to
    the user as theirs -- and the way that rule is enforced is by carrying the
    provenance in the data rather than by asking the prompt to remember it.
    """

    values: Mapping[str, Any] = field(default_factory=dict)

    def render(self) -> str | None:
        if not self.values:
            return None
        lines = ["User preferences (snapshot; changes apply to the next conversation):"]
        for key in sorted(self.values):
            entry = self.values[key]
            if isinstance(entry, Mapping):
                value = entry.get("value")
                source = entry.get("source", "unknown")
                seen = entry.get("seen_at")
                provenance = (
                    "stated by the user"
                    if source != "default" and seen
                    else "system default, never confirmed by the user"
                )
                lines.append(f"- {key}: {value} ({provenance})")
            else:
                lines.append(f"- {key}: {entry}")
        return "\n".join(lines)


# Which venues the market-session line speaks about.
#
# A fixed, deployment-level list and emphatically **not** the exchanges this user
# holds. Naming those would put the shape of a portfolio into the prompt, which
# is the rule at the top of this module arrived at from the other direction: it
# is not a number, but "this user trades Shanghai" is exactly the kind of fact a
# prompt must not carry and a tool result may.
MARKET_CLOCK_EXCHANGES = ("XNYS", "XNAS", "ARCX", "XSHG", "XHKG", "CRYPTO")


def market_clock_status(
    moment: datetime, exchanges: Sequence[str] = MARKET_CLOCK_EXCHANGES
) -> str:
    """One line saying which venues are trading at `moment`.

    Open or closed, and no closing time. The omission is deliberate: a close time
    invites the model to say "the market closes in 42 minutes", and that 42 is a
    number the model computed rather than one a tool returned. Whether a price is
    live or settled already travels with the price, in `data_quality`.

    A venue the capture cannot speak for says so by name. That is the horizon
    refusal reaching the one surface a person actually reads, which is the whole
    argument for `valid_through` being loud rather than silently extrapolated.
    """
    parts: list[str] = []
    for exchange in exchanges:
        try:
            session = market_clock.session_containing(exchange, moment)
        except market_clock.CalendarUnavailable as unavailable:
            parts.append(f"{exchange} unknown ({unavailable.coverage})")
            continue
        parts.append(f"{exchange} {'open' if session is not None else 'closed'}")
    return ", ".join(parts)


@dataclass(frozen=True, slots=True)
class EnvironmentContext:
    """Facts about now that the model cannot get from a tool.

    Small on purpose, and every field is here because a wrong answer follows from
    its absence: without the date the model guesses at "today", and without the
    base currency it picks one.
    """

    now: datetime
    base_currency: str
    timezone: str
    # Stays a refusal by default rather than a fabricated session. A caller that
    # forgets to pass one gets "we did not look", which is the honest answer and
    # the one every test that omits the field is entitled to.
    market_clock: str = "unknown (not supplied for this turn)"

    def render(self) -> str:
        return "\n".join(
            [
                "Environment:",
                f"- time: {self.now.strftime(_ENV_TIME_FORMAT)} (minute precision)",
                f"- user timezone: {self.timezone}",
                f"- base currency: {self.base_currency}",
                f"- market session: {self.market_clock}",
            ]
        )


@dataclass(frozen=True, slots=True)
class ThreadContext:
    """Everything build_context needs, already loaded.

    A plain data holder, so assembly is a pure function of it. That is what makes
    the cache discipline testable: the same ThreadContext must produce the same
    bytes, and a test can assert it without a model or a database.
    """

    system_prompt: str
    prompt_version: str
    toolset_version: str
    tool_definitions: Sequence[Mapping[str, Any]]
    environment: EnvironmentContext
    history: Sequence[Mapping[str, Any]] = ()
    user_message: str = ""
    preferences: Preferences = field(default_factory=Preferences)
    # Blank until Block 05. Left as explicit empty segments rather than omitted,
    # so the day skills land they slot into a place that already exists and the
    # prefix layout does not shift underneath every recorded trace.
    always_skills: Sequence[str] = ()
    skill_index: Sequence[str] = ()
    skillset_version: str | None = None
    compaction_summary: str | None = None


@dataclass(frozen=True, slots=True)
class AssembledPrompt:
    system: tuple[dict[str, Any], ...]
    messages: tuple[dict[str, Any], ...]
    tools: tuple[dict[str, Any], ...]

    def prefix_fingerprint(self) -> str:
        """A stable digest of everything that must not change within a thread.

        For asserting cache discipline in tests and for logging when it breaks.
        Covers tools plus every system block except the growing ones, which is
        exactly the span a breakpoint protects.
        """
        stable = [b for b in self.system if not b.get("_volatile")]
        return json.dumps(
            {"tools": list(self.tools), "system": stable}, sort_keys=True, ensure_ascii=False
        )


def build_context(ctx: ThreadContext) -> AssembledPrompt:
    """Assemble the nine segments.

    Re-derived from `ThreadContext` on every call rather than mutated in place.
    That is the same discipline compaction follows -- `message` stores the
    conversation that actually happened and is never rewritten, so a summary can
    be regenerated and a bad one cannot corrupt the record.
    """
    system: list[dict[str, Any]] = [_text(ctx.system_prompt)]

    # [2] and [3]: skills. Empty until Block 05.
    for skill in ctx.always_skills:
        system.append(_text(skill))
    if ctx.skill_index:
        system.append(_text("Available skills:\n" + "\n".join(ctx.skill_index)))

    # [5] the preference snapshot, still inside the stable prefix.
    rendered_prefs = ctx.preferences.render()
    if rendered_prefs:
        system.append(_text(rendered_prefs))

    # The breakpoint goes on the last stable block. The provider renders tools
    # before system, so one marker here caches tools and system together -- there
    # is no separate tools breakpoint to place, and trying to add one would spend
    # one of the four available for nothing.
    system[-1]["cache_control"] = {"type": "ephemeral"}

    # [6] semi-stable: a summary changes only when compaction runs, so it sits
    # after the breakpoint. Putting it before would mean every compaction
    # invalidated the core prompt as well as the history it replaced.
    if ctx.compaction_summary:
        system.append(_volatile(ctx.compaction_summary))

    # [7] environment. Volatile by construction -- it carries the clock.
    system.append(_volatile(ctx.environment.render()))

    messages: list[dict[str, Any]] = [dict(m) for m in ctx.history]
    if ctx.user_message:
        messages.append({"role": "user", "content": ctx.user_message})

    return AssembledPrompt(
        system=tuple(system),
        messages=tuple(messages),
        tools=tuple(dict(t) for t in ctx.tool_definitions),
    )


def _text(body: str) -> dict[str, Any]:
    return {"type": "text", "text": body}


def _volatile(body: str) -> dict[str, Any]:
    """A system block that is expected to change between requests.

    The marker is ours, stripped before the request goes out. It exists so
    `prefix_fingerprint` can tell "this block is allowed to differ" from "this
    block differing is a bug", which no amount of inspecting the text can.
    """
    return {"type": "text", "text": body, "_volatile": True}


def for_provider(prompt: AssembledPrompt) -> dict[str, Any]:
    """Strip internal markers and hand back exactly what gets sent."""
    return {
        "system": [
            {k: v for k, v in block.items() if not k.startswith("_")}
            for block in prompt.system
        ],
        "messages": list(prompt.messages),
        "tools": list(prompt.tools),
    }
