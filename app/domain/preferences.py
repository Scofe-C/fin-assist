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
    "risk_tolerance": "moderate",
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
