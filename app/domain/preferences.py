"""What a preference is, and which of five things a stored one is.

Block 02 section 8 and Block 07 section 3. Pure, no I/O: this module owns the
closed sets and the one decision made over them, and `app/store/preferences.py`
owns the rows.

## The rule this exists for

**The agent must be able to tell "your preference" from "a value we made up so
the code always has one to read."** Block 02 states the consequence in one
sentence and it is the sharpest sentence in that document: an agent that says
"given your moderate risk tolerance..." to somebody who never said any such thing
has hallucinated -- and the source of the hallucination is the database, not the
model. Nothing in a prompt can be relied on to remember that distinction, so it
travels in the data, and the shape it travels as is `Tier`.

Five tiers, three of which may be attributed to the user and two of which may
not. `ATTRIBUTABLE` is the whole of that judgement, as a value a test can assert
over rather than a sentence somebody has to read.

## Why `proposed` is not a sixth tier

Block 02's table has six rows and calls itself five, and the discrepancy is real
rather than a typo: the sixth is `chat + proposed -> does not enter the prompt at
all`. That is not a rendering, it is an exclusion, and putting it here would make
every caller responsible for remembering to skip a status.

So it lives in the `WHERE` clause of `store/preferences.active_for` instead, and
`tier_of` **raises** on a proposed entry. A renderer that can be handed one is a
renderer that can leak an unconfirmed guess into a prompt; a function that raises
turns that into a loud failure, and the store makes it unreachable.

## Why these five keys and no more

Block 02: **anything computable does not live here.** "68% of your book is in
technology" is `positions_as_of()` answering a question, not a preference, and
storing it would create a second copy that goes stale. This table holds only what
cannot be computed -- what the user wants, not what the user has.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

# The `pref_key` values this build knows. A closed set, because `DEFAULTS` must
# cover it exactly -- Block 02's reason for defaults existing at all is that
# downstream code can always read an active value, and a key with no default
# breaks that promise for the one key nobody remembered.
PREF_KEYS: Final[tuple[str, ...]] = (
    "risk_tolerance",
    "horizon",
    "exclusions",
    "goals",
    "report_focus",
)

# The fallback values, and their specific settings genuinely do not matter --
# Block 02 says so outright. They exist so a reader always finds a row, and an
# agent is **forbidden** from citing them until somebody has seen them, which is
# what makes their content uninteresting. Choosing sensible-looking ones anyway,
# because a nonsense default would show up in a screenshot one day.
DEFAULTS: Final[Mapping[str, Any]] = {
    "risk_tolerance": 20,
    "horizon": "long_term",
    "exclusions": [],
    "goals": None,
    "report_focus": "risk",
}

# The three columns of migration 007, as three closed sets. Kept here rather than
# read off the CHECK constraints because `domain/` may not import `store/`, and
# duplicated deliberately: a value this module accepts that the table refuses is
# an error at insert time, which is where it should be.
SOURCES: Final[tuple[str, ...]] = ("default", "form", "chat")
STRENGTHS: Final[tuple[str, ...]] = ("stated", "inferred")
STATUSES: Final[tuple[str, ...]] = ("proposed", "active", "rejected", "superseded")

# The five renderings, as tokens. Ordered from strongest evidence to weakest, so
# reading the tuple reads as the argument it encodes.
FORM_ACTIVE: Final = "form_active"
CHAT_STATED: Final = "chat_stated"
CHAT_INFERRED: Final = "chat_inferred"
DEFAULT_SEEN: Final = "default_seen"
DEFAULT_UNSEEN: Final = "default_unseen"

TIERS: Final[tuple[str, ...]] = (
    FORM_ACTIVE,
    CHAT_STATED,
    CHAT_INFERRED,
    DEFAULT_SEEN,
    DEFAULT_UNSEEN,
)

# Which tiers may be described to the user as **their** preference.
#
# `DEFAULT_SEEN` is deliberately outside it, and that is the line most likely to
# be argued with. A user who opened `/settings`, saw `risk_tolerance: moderate`
# and changed nothing has not told us anything -- silence is not assent, and the
# gap between "did not object" and "chose" is exactly the gap an agent would
# paper over. It may be called a default setting the user has seen; it may not be
# called their preference.
ATTRIBUTABLE: Final[frozenset[str]] = frozenset({FORM_ACTIVE, CHAT_STATED, CHAT_INFERRED})


class UnrenderablePreference(ValueError):
    """A stored preference that must never reach a prompt.

    Raised rather than rendered defensively, because every caller that could
    produce one is reading through `store/preferences.active_for`, whose statement
    cannot return it. So this firing means the two have drifted, and drifting
    silently is how an unconfirmed guess becomes something the agent believes.
    """


@dataclass(frozen=True, slots=True)
class PreferenceEntry:
    """One `user_preference` row, as everything above the store sees it.

    Owned here for the reason `domain/types.py` gives about `Txn` and `Position`:
    `domain/` may not import `store/`, and a prompt builder that had to import a
    store dataclass to name its own input would invert the layering.
    """

    key: str
    value: Any
    source: str
    status: str
    inference_strength: str | None = None
    seen_at: datetime | None = None
    evidence_quote: str | None = None


def tier_of(entry: PreferenceEntry) -> str:
    """Which of the five renderings this entry gets.

    Total over everything the table can hold except `proposed`, and exhaustive by
    construction: `source` has three values, `chat` splits on `inference_strength`
    (which the `strength_only_for_chat` CHECK makes non-null exactly there), and
    `default` splits on `seen_at`. `form` does not split, because a form is its own
    evidence -- there is no weaker way to have filled one in.
    """
    if entry.status == "proposed":
        raise UnrenderablePreference(
            f"{entry.key!r} is a proposed preference: unconfirmed, and Block 02 section 8 "
            "keeps it out of every prompt. It should not have been read on this path"
        )
    if entry.source == "form":
        return FORM_ACTIVE
    if entry.source == "chat":
        return CHAT_STATED if entry.inference_strength == "stated" else CHAT_INFERRED
    return DEFAULT_SEEN if entry.seen_at is not None else DEFAULT_UNSEEN


def is_attributable(entry: PreferenceEntry) -> bool:
    """Whether this may be described to the user as their own preference."""
    return tier_of(entry) in ATTRIBUTABLE


def render_value(value: Any) -> str:
    """One preference value, as a stable string.

    Deterministic because it lands in the cached prompt prefix: `sort_keys` so a
    dict written twice reads the same, and `ensure_ascii=False` because the source
    language rule is about *this codebase* and a user's own exclusion list may be
    in any language.

    Scalars render bare. `"moderate"` with quotes around it invites the model to
    quote them back, and a JSON string is not what a person said.
    """
    if value is None:
        return "none set"
    if isinstance(value, str):
        return value
    if isinstance(value, bool | int | float):
        return json.dumps(value)
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(", ", ": "))


def defaults_for(user_keys: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """`DEFAULTS`, as a fresh mutable copy.

    A function rather than the mapping itself because `exclusions` is a list: a
    caller mutating the module constant would change the default for every user in
    the process, and it would do it silently.
    """
    out = {key: json.loads(json.dumps(DEFAULTS[key])) for key in PREF_KEYS}
    if user_keys:
        out.update(user_keys)
    return out


def to_snapshot(entries: Mapping[str, PreferenceEntry]) -> dict[str, Any]:
    """The snapshot as `conversation.preference_snapshot` holds it.

    Here rather than in the store because the shape belongs to the dataclass, the
    way `domain/money.serialize` owns how a Decimal crosses a boundary. The store
    writes the column; what goes in it is this module's business.

    `seen_at` becomes an ISO string, which is the only field that is not already
    JSON. It is carried at all because `tier_of` splits a default on it -- drop it
    and every stored default reads as never seen, which is the safe direction but
    the wrong answer.
    """
    return {
        key: {
            "value": entry.value,
            "source": entry.source,
            "status": entry.status,
            "inference_strength": entry.inference_strength,
            "seen_at": entry.seen_at.isoformat() if entry.seen_at else None,
            "evidence_quote": entry.evidence_quote,
        }
        for key, entry in entries.items()
    }


def from_snapshot(document: Mapping[str, Any]) -> tuple[PreferenceEntry, ...]:
    """Read a stored snapshot back. Sorted, so the prefix cannot depend on jsonb order.

    Postgres `jsonb` does not preserve key order -- it stores an object sorted by
    key length and then bytewise -- so a caller relying on iteration order would get
    something stable but arbitrary. Sorting here makes it stable *and* explicable,
    and `Preferences.render` sorts again rather than trusting this, because the two
    have different reasons and only one of them is about storage.
    """
    return tuple(
        PreferenceEntry(
            key=key,
            value=body.get("value"),
            source=body.get("source", "default"),
            status=body.get("status", "active"),
            inference_strength=body.get("inference_strength"),
            seen_at=datetime.fromisoformat(body["seen_at"]) if body.get("seen_at") else None,
            evidence_quote=body.get("evidence_quote"),
        )
        for key, body in sorted(document.items())
    )


# -- what a person is allowed to write -------------------------------------------
#
# Block 02 fixes the five keys and their defaults and says nothing about the space
# of values, because nothing wrote one until Unit 30b. These are that decision.
#
# Two of the five are **closed sets**, and the reason is not validation hygiene:
# a free-text `horizon` would have to be displayed in whatever language it was
# typed in, inside a page that is otherwise translated, and it would reach the
# prompt as an uncontrolled string. A closed set has a message key per member in
# both catalogues, which is what makes the value renderable at all.
#
# `risk_tolerance` **was** a third, and a reader asked the question that ended it:
# what is "moderate"? Nothing in this codebase could answer, because nothing
# computed from the word -- it reached the prompt as a word and the model made of
# it what it liked. It is a number now, and a number the user picks rather than
# one this file assigns to a label, because assigning one would be this codebase
# stating a threshold it does not enforce.
#
# The digits are not free. A label carries no number, so an answer mentioning it
# has nothing for `numeric_verify` to check; `20%` in the same sentence is a claim
# with no tool behind it. What makes it safe is `ATTRIBUTABLE` above, reused: a
# value the user themselves put on record is quotable, and one this module made up
# is not -- the same line, for the same reason, one channel over.

# Which control a key gets, and which of the four rules below normalises it.
VALUE_KINDS: Final[Mapping[str, str]] = {
    "risk_tolerance": "number",
    "horizon": "choice",
    "exclusions": "list",
    "goals": "text",
    "report_focus": "choice",
}

VALUE_CHOICES: Final[Mapping[str, tuple[str, ...]]] = {
    "horizon": ("short_term", "medium_term", "long_term"),
    "report_focus": ("risk", "performance", "allocation"),
}

# What `risk_tolerance` is a number **of**: the peak-to-trough fall the user is
# willing to hold through, in whole percent.
#
# Whole percent and not a `Decimal`, and the two halves of that are separate
# decisions. It is not money, so `check_no_float_money.py` has nothing to say and
# `Decimal` would buy precision nobody asked for -- the difference between 20% and
# 20.5% is not a distinction anyone drawing this line is making. And an integer is
# the one numeric type `jsonb` round-trips without a spelling question: `20`
# stored and read back is `20`, where `20.0` and `20` are two renderings of one
# value and would make `unchanged` answer wrong.
#
# The bounds leave this process -- the form sets `min` and `max` from them -- for
# the reason `MAX_VALUE_LENGTH` gives: a second copy in the frontend silently
# truncates at the old figure the day one of these moves.
MIN_VALUE: Final[Mapping[str, int]] = {"risk_tolerance": 1}
MAX_VALUE: Final[Mapping[str, int]] = {"risk_tolerance": 100}

# Bounds on the two free-form keys. `exclusions` lands in the cached prompt prefix
# and `goals` lands in a system prompt with a 1500-token budget, so these are a
# limit on what one user can spend of a shared thing rather than a database
# constraint -- `pref_value` is `jsonb` and has none.
MAX_EXCLUSIONS: Final = 20
MAX_EXCLUSION_LENGTH: Final = 64
MAX_GOALS_LENGTH: Final = 500

# The same two numbers keyed by `pref_key`, because they leave this process: a
# form's `maxLength` attribute is set from them, and a second copy in the frontend
# would truncate at the old figure the day one of these moves, silently. Absent
# where the bound does not apply -- a choice key has no length limit, and "no
# limit" must not be written as a large number that a reader would compare against.
MAX_VALUE_LENGTH: Final[Mapping[str, int]] = {
    "exclusions": MAX_EXCLUSION_LENGTH,
    "goals": MAX_GOALS_LENGTH,
}
MAX_VALUE_ITEMS: Final[Mapping[str, int]] = {"exclusions": MAX_EXCLUSIONS}

# What a write can answer. A 200 with a token, the shape `AckOut` already uses:
# the page has to tell an invalid value from an unknown key, and prose in a
# `problem+json` body is absent from `openapi.json` and forbidden in the frontend.
#
# `unchanged` is not a formality. This table is append-only and its promise is that
# you can ask how your risk tolerance moved over six months; a no-op save that
# appended a row identical to its predecessor would fill that history with events
# that did not happen.
WRITE_OUTCOMES: Final[tuple[str, ...]] = (
    "updated",
    "unchanged",
    "invalid_value",
    "unknown_key",
)

# The proposal path's three vocabularies, kept apart on purpose. They describe
# three different events and a caller that merged any two of them would be unable
# to tell "the model wrote nonsense" from "we already know this".
#
# `PROPOSAL_REFUSALS` in `domain/pref_annotation` is the fourth, and it is the one
# that never reaches a reader: a marker that could not be read is a log line.

# What `store.preferences.propose` can answer. Only the first writes a row.
#
# `no_change` is `unchanged` one channel over, and it exists for the same reason:
# a proposal that would store the value already stored asks the reader to confirm
# something that is already true, and accepting it would append a change of mind
# nobody had. It is also what stops a model re-proposing forever -- an accepted
# proposal sets no `rejected_at`, so the cooldown below never arms for it.
PROPOSAL_OUTCOMES: Final[tuple[str, ...]] = (
    "proposed",
    "no_change",
    "cooldown",
    "conversation_capped",
    "locked",
)

# What a card's decision can answer. `stale` is not an error: a report read three
# weeks after it was written may carry a proposal whose key has been set from the
# form since, and confirming it then would undo a change the reader made later.
DECISION_OUTCOMES: Final[tuple[str, ...]] = (
    "accepted",
    "declined",
    "not_found",
    "stale",
    "already_decided",
)

# What recording a card's rendering can answer. `already_seen` is separate from
# `marked` because `seen_at` is monotonic -- the second render of the same card
# is the ordinary case, not a failure, and the expiry clock still runs from the
# first.
SEEN_OUTCOMES: Final[tuple[str, ...]] = ("marked", "already_seen", "not_found")


class InvalidPreferenceValue(ValueError):
    """A submitted value this key cannot hold.

    Raised rather than returned as a token because `normalise` has one honest
    answer and several ways of being wrong, and the caller turns it into
    `invalid_value` at the one boundary that has an outcome vocabulary. The
    message is for a log, never for a reader: the frontend renders from the token.
    """


def normalise(key: str, value: Any) -> Any:
    """The value as it will be stored, or `InvalidPreferenceValue`.

    Pure, and here rather than in the route for the reason DEPENDENCIES gives about
    idempotency: `unchanged` is decided by comparing a submitted value against a
    stored one, and that comparison is only meaningful if both went through the
    same normalisation. A form that submits " Defense " and a form that submits
    "defense" are the same preference, and a store that could not tell would append
    a row saying somebody changed their mind.
    """
    kind = VALUE_KINDS.get(key)
    if kind is None:
        raise InvalidPreferenceValue(f"{key!r} is not a known preference key")
    if kind == "number":
        return _normalise_number(key, value)
    if kind == "choice":
        allowed = VALUE_CHOICES[key]
        if not isinstance(value, str) or value not in allowed:
            raise InvalidPreferenceValue(f"{key!r} must be one of {list(allowed)}")
        return value
    if kind == "text":
        if value is None:
            return None
        if not isinstance(value, str):
            raise InvalidPreferenceValue(f"{key!r} must be text or null")
        text = value.strip()
        if len(text) > MAX_GOALS_LENGTH:
            raise InvalidPreferenceValue(
                f"{key!r} is limited to {MAX_GOALS_LENGTH} characters"
            )
        # Empty submits as null. "Missing" and "empty" are different everywhere
        # else in this product, and a stored "" would render as a blank line where
        # "none set" is the true statement.
        return text or None
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise InvalidPreferenceValue(f"{key!r} must be a list of strings")
    out: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = item.strip()
        if not text:
            continue
        if len(text) > MAX_EXCLUSION_LENGTH:
            raise InvalidPreferenceValue(
                f"each entry of {key!r} is limited to {MAX_EXCLUSION_LENGTH} characters"
            )
        # Deduplicated case-insensitively, keeping the first spelling. The reader's
        # own order is kept rather than sorted: two orderings are two different
        # stored values, and the prefix cache needs only that equal values render
        # equally. Sorting would be the system editing what somebody wrote.
        folded = text.casefold()
        if folded in seen:
            continue
        seen.add(folded)
        out.append(text)
    if len(out) > MAX_EXCLUSIONS:
        raise InvalidPreferenceValue(f"{key!r} is limited to {MAX_EXCLUSIONS} entries")
    return out


def _normalise_number(key: str, value: Any) -> int:
    """A whole-percent preference, or `InvalidPreferenceValue`.

    A form posts strings, so a string of digits is accepted and is the ordinary
    case. What is refused is everything that would store a value the reader did
    not type: a float, because `20.0` and `20` are two spellings of one number and
    `unchanged` compares stored values; a bool, because `isinstance(True, int)`
    and `True` would land in the table as `1`; and anything outside the bounds.

    `int(text)` on a decimal string raises rather than truncating, which is the
    answer this wants -- silently storing 20 for a typed "20.6" is the system
    editing what somebody wrote.
    """
    if isinstance(value, bool):
        raise InvalidPreferenceValue(f"{key!r} must be a whole number, not a boolean")
    if isinstance(value, str):
        try:
            value = int(value.strip())
        except ValueError:
            raise InvalidPreferenceValue(
                f"{key!r} must be a whole number, got {value!r}"
            ) from None
    if not isinstance(value, int):
        raise InvalidPreferenceValue(f"{key!r} must be a whole number, got {value!r}")
    low, high = MIN_VALUE[key], MAX_VALUE[key]
    if not low <= value <= high:
        raise InvalidPreferenceValue(f"{key!r} must be between {low} and {high}")
    return value
