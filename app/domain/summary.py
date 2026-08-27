"""What a compaction summary may contain. Pure, zero I/O.

The enforcer of ARCHITECTURE.md section 6's **summaries never restate specific
numbers**, and deliberately stricter than `numeric_verify` over answers: a summary
has no transcript to be checked against, so every number in one is unsourced by
construction. Why that inverts the bias, why a date is refused for the same reason
as a price, and why any bracketed span is refused are in `dependencies.md`, "A
compaction pass that costs anything".

The summary is written in **English**, which the prompt asks for and the CJK rule
makes enforceable rather than hopeful: the ordinary Chinese words for "some" and
"together" begin with the character for one, so a Chinese summary is almost certain
to be refused. That is the intended outcome, and it is written down here because it
is the wrong thing to meet as a mystery. The summary is never shown to a reader, so
a fixed language costs nothing a user can see.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from app.domain import zh_numerals as zh
from app.domain.numeric_verify import extract_numbers

# Why a summary was refused, as a closed set a caller switches on to write the repair
# instruction. `describe` is the only place that turns them into words.
DEFECT_KINDS: Final[tuple[str, ...]] = ("digits", "cjk_numeral", "marker")

DefectKind = Literal["digits", "cjk_numeral", "marker"]

# Any bracketed span, not `numeric_verify.split_annotations`' grammar-aware reading,
# which would let a malformed marker through as "not an annotation".
_MARKER_RE = re.compile(r"\[[^\]]*\]")

# Every character carrying a numeric value in Chinese: the digits, the small units and
# the scales. Built from `zh_numerals` so a vocabulary that grows there grows here.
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

    All of them, not the first: a model told about one number out of four writes three
    more summaries.
    """
    found: list[SummaryDefect] = [
        SummaryDefect(kind="marker", fragment=match.group(0), start=match.start())
        for match in _MARKER_RE.finditer(text)
    ]
    # A marker is reported once, as a marker, so blank it before the digit scan --
    # `[t1:quotes.0.price]` would otherwise be three fragments to quote back. Filler of
    # equal length, as `mask_non_financial` does, so every offset below still holds.
    scannable = _MARKER_RE.sub(lambda match: " " * len(match.group(0)), text)
    # `mask=False` is the point: nothing here is exempt, timestamps included.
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

    Quotes the fragments back, because "a number was found" is not actionable.
    """
    if not defects:
        return ""
    quoted = ", ".join(f'"{defect.fragment}"' for defect in defects)
    kinds = sorted({defect.kind for defect in defects})
    return f"{len(defects)} disallowed fragment(s) [{', '.join(kinds)}]: {quoted}"


def acceptable(summary: str) -> bool:
    """Whether this summary may be used at all.

    Emptiness is not in `DEFECT_KINDS` because a repair instruction cannot quote it
    back, so `False` with no defects means the provider produced nothing.
    """
    return bool(summary.strip()) and not defects_in(summary)
