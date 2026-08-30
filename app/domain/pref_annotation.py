"""The `[pref:...]` marker's grammar, and nothing else.

Block 07 section 3.2. A preference is proposed by the model annotating its own
answer, the same mechanism the provenance markers use, so a proposal costs no
extra model call at all.

`numeric_verify` owns the marker's **outer** shape -- it has to, because a marker
that function does not recognise is left in the prose for a reader to see and has
its digits extracted as the model's own claims. This module owns what is inside
one, and it is separate for the reason `domain/preferences.py` is separate from
`store/preferences.py`: the grammar is a decision, the row is a consequence.

## The grammar

    [pref:exclusions+="defense" | strength=stated | quote="I don't want defence"]
    [pref:risk_tolerance="conservative" | strength=inferred | quote="..."]

One operand, always quoted. `=` sets, and `+=` appends one item to a list-valued
key -- which is `exclusions` and, today, only `exclusions`. Any other pairing is
`bad_operator` rather than a guess: `risk_tolerance+="moderate"` has no meaning
that is safe to invent on somebody's behalf.

## Every refusal is a token, and nothing raises

The caller is a chat turn that has already answered. A malformed marker must cost
the reader nothing -- not a failed turn, not a repair round trip, not a sentence
about grammar. So `parse` returns a refusal the caller logs, and the answer goes
out unchanged with the marker stripped, exactly as a well-formed one does.

That is a different policy from the one the number markers get, and deliberately:
an unparseable `[calc:]` means a figure has no provenance, which is a reason to
withhold prose. An unparseable `[pref:]` means we did not learn something, which
is the state the system was already in.

## What this module does not decide

Whether the quote is real. A quote the user never wrote is a fabricated quote, and
the check for it needs the conversation -- so it lives in `services/preferences`,
beside the row it writes. This module only bounds its length.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final

from app.domain.preferences import (
    PREF_KEYS,
    STRENGTHS,
    VALUE_KINDS,
    InvalidPreferenceValue,
    normalise,
)

# Section 3.4: one complete sentence from a single message, 200 characters. The
# bound is on the stored text rather than on an offset into `message.content`,
# because an offset would go wrong the day anything pre-processes that column and
# a quote that no longer matches its own message is worse than no quote.
MAX_QUOTE_LENGTH: Final = 200

SET: Final = "="
APPEND: Final = "+="
OPERATORS: Final[tuple[str, ...]] = (SET, APPEND)

# Why a marker could not be read. Grammar only: what happens to a marker that
# *was* read is the store's vocabulary, and merging the two would put "the model
# wrote nonsense" and "we already know this" in one closed set.
PROPOSAL_REFUSALS: Final[tuple[str, ...]] = (
    "unparseable",
    "unknown_key",
    "bad_operator",
    "bad_strength",
    "invalid_value",
    "value_not_quoted",
    "quote_empty",
    "quote_too_long",
)

# The body, i.e. what sits between `[pref:` and `]`. Whitespace around the two
# separators is optional because a model will write it either way and neither
# spelling means anything different.
#
# **The operand's quotes are optional too, and that was found by running it.** A real
# turn wrote `risk_tolerance=conservative` -- no quotes, because the value is one bare
# word -- and a grammar that demanded them refused a well-formed proposal, logged
# `unparseable`, and told the reader nothing. Quoting a single token carries no meaning
# that this parser acts on, so refusing over it spends a preference on punctuation.
#
# The quote itself is **not** optional: it holds spaces and punctuation and its
# delimiters are the only thing that says where it ends. Strictness belongs on the
# things that carry meaning -- the key, the operator, the strength, and whether the
# quote is really the user's -- and not here.
_BODY_RE = re.compile(
    r"""^\s*
    (?P<key>[a-z_]+)
    (?P<op>\+?=)
    \s*(?:"(?P<value>[^"]*)"|(?P<bare>[^|"]+))
    \s*\|\s*strength\s*=\s*(?P<strength>[a-z]+)
    \s*\|\s*quote\s*=\s*"(?P<quote>[^"]*)"
    \s*$""",
    re.VERBOSE,
)


@dataclass(frozen=True, slots=True)
class PrefProposal:
    """One readable marker. Says nothing yet about whether it will be written."""

    key: str
    op: str
    operand: str
    strength: str
    quote: str


@dataclass(frozen=True, slots=True)
class PrefRefusal:
    """A marker that could not be read, and which of `PROPOSAL_REFUSALS` it is."""

    reason: str


def parse(body: str) -> PrefProposal | PrefRefusal:
    """Read one marker body. Total: every failure is a token, nothing raises."""
    match = _BODY_RE.match(body)
    if match is None:
        return PrefRefusal("unparseable")

    key = match.group("key")
    if key not in PREF_KEYS:
        return PrefRefusal("unknown_key")

    op = match.group("op")
    if op not in OPERATORS:  # pragma: no cover - the pattern admits only these two
        return PrefRefusal("bad_operator")
    # `+=` is defined by the key's shape, not by the key's name: appending to a
    # choice is not a stricter version of setting it, it is a sentence with no
    # meaning. The reverse -- `exclusions="defense"` -- is refused for the same
    # reason rather than read as "replace the list with one item", because a
    # marker that silently deletes four exclusions is the worst reading available.
    if (op == APPEND) != (VALUE_KINDS[key] == "list"):
        return PrefRefusal("bad_operator")

    if match.group("strength") not in STRENGTHS:
        return PrefRefusal("bad_strength")

    quote = match.group("quote").strip()
    if not quote:
        return PrefRefusal("quote_empty")
    if len(quote) > MAX_QUOTE_LENGTH:
        return PrefRefusal("quote_too_long")

    quoted = match.group("value")
    operand = quoted if quoted is not None else match.group("bare").strip()
    proposal = PrefProposal(
        key=key,
        op=op,
        operand=operand,
        strength=match.group("strength"),
        quote=quote,
    )
    # Checked here rather than at the insert so that "the model named a value this
    # key cannot hold" is a grammar refusal like the others. `merge` is called
    # again later against the value stored at that moment; this one only proves
    # the operand is admissible at all.
    try:
        merged = merge(proposal, current=None)
    except InvalidPreferenceValue:
        return PrefRefusal("invalid_value")

    # A numeric key opens a channel the closed vocabularies did not, and this closes
    # it. The evidence rule already demands the quote be verbatim in something the
    # user wrote -- but nothing tied the *operand* to the quote, and with three
    # allowed words that barely mattered. With a percent it does: a real sentence
    # beside an invented number is a fabricated figure carrying a genuine receipt,
    # which is worse than an obvious lie because the receipt checks out.
    #
    # The digits have to be the user's own. "a quarter of my portfolio" proposing 25
    # is refused, and that is the same rule as everywhere else on this boundary --
    # the model does not compute a number, it reads one.
    if VALUE_KINDS[key] == "number" and not _quotes_number(quote, merged):
        return PrefRefusal("value_not_quoted")
    return proposal


def _quotes_number(quote: str, value: int) -> bool:
    """Whether the user's own sentence contains this number.

    Bounded by digits on both sides, so a proposal of 2 is not satisfied by the 2 in
    "25%" and a proposal of 25 is not satisfied by "250". The lookarounds are the
    whole function: `str(value) in quote` passes both.
    """
    return re.search(rf"(?<!\d){re.escape(str(value))}(?!\d)", quote) is not None


def merge(proposal: PrefProposal, *, current: Any) -> Any:
    """The value this proposal would store, given what is stored now.

    Through `normalise`, which is the whole reason that function is in `domain/`:
    a proposed value and a form value are only comparable if both went through it,
    and the comparison is what tells a proposal that changes something from one
    that asks the reader to confirm what they already have.

    Raises `InvalidPreferenceValue`, which `parse` turns into a token and the
    caller has already had the chance to.
    """
    if proposal.op == SET:
        return normalise(proposal.key, proposal.operand)
    existing = current if isinstance(current, list) else []
    return normalise(proposal.key, [*existing, proposal.operand])
