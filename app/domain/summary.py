"""What a compaction summary may contain. Pure, zero I/O.

Compaction layer 2 replaces earlier turns of a conversation with a few sentences
of model-written prose. Block 04 attaches one warning to that idea and calls it
the most insidious correctness risk in the project, which it is:

    a holding's value that lands in a summary becomes a fact with no `as_of` and
    no tool call to explain where it came from, and it walks past every staleness
    check in the system

ARCHITECTURE.md section 6 carries the same rule in one line -- **summaries never
restate specific numbers** -- and until this unit it had no enforcer, because
there was no summary. This module is the enforcer.

## Why the rule is "no digits" and not "no wrong numbers"

There is nothing to check a summary against. An answer is verified against the
turn's transcript, so `numeric_verify` can ask whether a figure was sourced and
let a date through: `mask_non_financial` exists to make sure a correct answer is
never withheld over a timestamp. A summary has no transcript and never will --
the tool results it would cite were cleared rounds ago and the conversation turns
it stands in for are the ones being removed. So the question "is this number
sourced" has one answer for every number in a summary, and it is no.

That inverts the bias. `numeric_verify` prefers a missed hallucination to a
blocked correct answer; this prefers a blocked summary to a number with no
provenance, because a blocked summary costs one retry and a number with no
provenance is quoted back tomorrow. Same domain, two entry points, opposite
directions -- the shape `verify_within` and `verify` already have.

A date is refused for the same reason as a price, and the argument is not that a
date is dangerous. It is that "the value on 2026-08-26" is exactly as unanchored
as "$412,880.14", and it is what a model writes when told not to write the
second. A rule with an exception in it is a rule a model negotiates with.

## Three defects, and why brackets are one of them

`digits` and `cjk_numeral` are the number rule. `marker` is a different failure
with the same cause: history goes back into the prompt **raw**, markers and all
(`store/conversations.history_for` says so and gives its reasons), so the turns
being summarized are full of `[t1:quotes.0.price]`. A model copying one into a
summary produces a receipt that points into a transcript that is not there -- and
worse, `t1` in a later turn names *that* turn's first tool call, so the ref does
not dangle, it resolves to the wrong thing. Any bracketed span is refused rather
than only a well-formed annotation, because a malformed `[t9:` is not better and
a summary has no other use for a bracket.

## The summary is written in English

Stated in the prompt and enforced here only as a side effect: a CJK numeral is a
defect, and the ordinary Chinese words for "some" and "together" begin with the
character for one. A Chinese summary is therefore almost certain to be refused,
which is the right outcome for a prompt that asks for English and the wrong one
to discover as a mystery. It is written down here because this file is where
somebody will come looking for the reason.

The summary is never shown to a reader -- it is context for the model, not copy
-- so a fixed language costs nothing a user can see, and it keeps the gate exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from app.domain import zh_numerals as zh
from app.domain.numeric_verify import extract_numbers

# Why a summary was refused, as a closed set. A caller switches on these to write
# the repair instruction, and `describe` is the only place that turns them into
# words.
DEFECT_KINDS: Final[tuple[str, ...]] = ("digits", "cjk_numeral", "marker")

DefectKind = Literal["digits", "cjk_numeral", "marker"]

# Any bracketed span. See the module docstring: the grammar-aware reading is
# `numeric_verify.split_annotations`, and it would let a malformed marker through
# on the grounds that it is not an annotation -- which is not a distinction worth
# having here.
_MARKER_RE = re.compile(r"\[[^\]]*\]")

# Every character that carries a numeric value in Chinese: the digits, the small
# units (ten, hundred, thousand) and the scales (wan, yi). Built from
# `zh_numerals` rather than typed out, so a vocabulary that grows for
# `numeric_verify` grows for this too.
_CJK_NUMERALS: Final[str] = "".join(
    (*zh.CJK_DIGITS, *zh.CJK_SMALL_UNITS, *zh.CJK_SCALES)
)
_CJK_RE = re.compile(f"[{_CJK_NUMERALS}]+")


@dataclass(frozen=True, slots=True)
class SummaryDefect:
    """One reason this summary cannot be used, and the text that caused it."""

    kind: DefectKind
    fragment: str
    start: int


def defects_in(text: str) -> tuple[SummaryDefect, ...]:
    """Every defect in a candidate summary, in the order they appear.

    All of them, not the first. The repair instruction names what to fix, and a
    model told about one number out of four writes three more summaries.
    """
    found: list[SummaryDefect] = [
        SummaryDefect(kind="marker", fragment=match.group(0), start=match.start())
        for match in _MARKER_RE.finditer(text)
    ]
    # A marker is reported once, as a marker. `[t1:quotes.0.price]` contains two
    # digit runs and reporting those as well turns one problem into three
    # fragments to quote back -- and the repair instruction is only useful if
    # what it names maps to what a writer has to change. Blanked with a filler of
    # equal length, the same trick `mask_non_financial` uses, so every offset
    # below still points where it did.
    scannable = _MARKER_RE.sub(lambda match: " " * len(match.group(0)), text)
    # Unmasked otherwise, which is the whole point -- see the module docstring
    # and `extract_numbers`' own `mask` argument.
    found.extend(
        SummaryDefect(kind="digits", fragment=number.raw, start=number.start)
        for number in extract_numbers(scannable, mask=False)
    )
    found.extend(
        SummaryDefect(kind="cjk_numeral", fragment=match.group(0), start=match.start())
        for match in _CJK_RE.finditer(scannable)
    )
    return tuple(sorted(found, key=lambda defect: defect.start))


def describe(defects: tuple[SummaryDefect, ...]) -> str:
    """The defects as a sentence, for a repair instruction and for a log line.

    Quotes the fragments back. "A number was found" is not actionable and a model
    given it rewrites the summary at random; "78769.46, 5%" names what to remove.
    """
    if not defects:
        return ""
    quoted = ", ".join(f'"{defect.fragment}"' for defect in defects)
    kinds = sorted({defect.kind for defect in defects})
    return f"{len(defects)} disallowed fragment(s) [{', '.join(kinds)}]: {quoted}"


def acceptable(summary: str) -> bool:
    """Whether this summary may be used at all.

    Emptiness is a defect of its own and is not in `DEFECT_KINDS`, because it is
    not something a repair instruction can quote back: there is nothing to name.
    A caller that gets `False` with no defects has an empty answer, which is the
    provider having produced nothing rather than the model having broken a rule.
    """
    return bool(summary.strip()) and not defects_in(summary)
