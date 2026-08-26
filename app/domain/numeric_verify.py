"""Check every number in model prose against the tool transcript.

This is the guardrail Block 04 makes a hard gate before chat reaches a user,
and the shape of it is fixed by one rule from ARCHITECTURE.md: **a check that
mutates output is not a check.** Nothing here edits a number, a verdict or a
sentence into agreement. It reports, and the caller fails the run. A patched
answer keeps the reasoning that produced the wrong one, so the artefact
contradicts itself while the provenance badge asserts a check that did not
really pass.

## The four layers, and which of them is here

    L0  tool receipts    every tool call is recorded with its result
    L1  number whitelist every number in the text traces to a tool value
    L2  recomputation    [calc:...] is recomputed in Decimal and compared
    L3  entity binding   [t1:path] points at a record whose symbol matches
                         the entity the sentence is about

L1-L3 are here. L0 is not, and the reason is worth stating because it looked
like a missing dependency: this module is pure, and L0 as written in the plan
is a database row in `agent_tool_call`. The guardrail does not need that row.
It runs in flight, inside the turn, where the loop is still holding every tool
result in memory -- so what L0 contributes is the *auditable* copy, the one
`context_retrieve` reads later and the one a post-hoc review trusts. Same
values, two lifetimes. The caller in `services/` passes the transcript in;
`domain/` reads no table, and import-linter enforces that.

## Where it is honestly blind

Stated here rather than in a README, because the failure of a verifier is
believing it covers more than it does:

  attribution     "MSFT fell 3.2%" when 3.2% was AAPL's. Both numbers are in
                  the whitelist. Caught by L3 only when the model annotated;
                  unannotated, it passes. The proximity heuristic below flags
                  it as `suspicious` and never blocks.
  causation       "it fell 3.2% because of weak earnings". The number is
                  right and the because is invented. Nothing here can see it.
  paraphrase      a number written as prose in a form the extractor does not
                  know. Regex scanning is a fixed grammar against an open one.

The first is why the annotation-coverage metric exists: it measures how often
the model annotates unprompted, which is what decides whether annotations can
later be made mandatory. Measure before mandating.

## Why false positives are the expensive failure

A verifier that blocks good answers gets switched off, and a switched-off
verifier catches nothing at all. So the whitelist is deliberately permissive
-- every legitimate way to render a tool value is accepted, dates and ordinals
and durations are stripped before extraction, and the proximity heuristic
warns rather than fails. Missing a hallucination costs one bad sentence that
the async judge may still catch. Blocking a correct one costs the feature.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, DivisionByZero, InvalidOperation
from typing import Literal

from app.domain import zh_numerals as zh
from app.domain.money import serialize

Severity = Literal["fail", "warn"]
Layer = Literal["L1", "L2", "L3", "BOUNDARY"]

# Currency marks that may lead a money figure. Escaped for the same reason the
# vocabulary in zh_numerals is: scripts/check_ascii_source.py scans app/.
CURRENCY = "$\u00a5\u20ac\u00a3\uffe5"

# How far either side of a number to look for an entity mention, in characters.
# Wide enough to cross "AAPL is down 3.2%", narrow enough not to reach the
# previous clause of a Chinese list, which is the construction that makes the
# heuristic guess wrong and the reason it only ever warns.
ENTITY_WINDOW = 24

# No hedge tolerance, and the absence is deliberate rather than unfinished.
#
# Block 04 asks for approximation words ("about", "close to") to widen tolerance
# to +/-5%, and says the widening applies only to a value marked [est]. Those
# two clauses cancel: the same table says an [est] value is *not compared at
# all*. A tolerance that only applies where no comparison happens can never
# fire, so implementing it would have produced a constant, a code path and a
# test that together assert nothing.
#
# What is implemented instead is the half that does bite: [est] is refused
# outright on money and on rates of return, so the escape hatch cannot be used
# where being vague is the actual harm. A hedged number with no [est] is
# checked strictly, which is the safe reading -- otherwise "about" would be a
# word the model could write to opt out of verification.


@dataclass(frozen=True, slots=True)
class ToolReceipt:
    """One tool call and what it returned.

    `seq` is 1-based because the annotation grammar is 1-based: `[t1:...]`
    refers to the first tool call of the turn. Off-by-one here would silently
    verify a number against the wrong tool's result, which is worse than not
    verifying it -- it would report success.
    """

    seq: int
    name: str
    result: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class Annotation:
    """A marker the model wrote into its prose.

    Three of the four kinds are provenance, attached to a number. `pref` is not:
    it is a proposed preference, it belongs to no number, and it is carried here
    only so that one function knows the whole marker vocabulary.
    """

    kind: Literal["ref", "calc", "est", "pref"]
    payload: str
    # Offset into the cleaned text where the marker sat, i.e. just past the
    # number it belongs to.
    offset: int


@dataclass(frozen=True, slots=True)
class TextNumber:
    """A number as the prose wrote it, already converted to a comparable value.

    `places` is the precision the text committed to, expressed as a power of
    ten, and it is what sets the tolerance rather than any fixed epsilon. It
    can be negative: "5.0 wan" writes one decimal place at a scale of ten
    thousand, so it claims the value only to the nearest thousand, and holding
    it to more than that would reject a correct sentence.
    """

    value: Decimal
    places: int
    raw: str
    start: int
    end: int
    unit: Literal["none", "percent", "scale", "currency"] = "none"


@dataclass(frozen=True, slots=True)
class Finding:
    layer: Layer
    severity: Severity
    claim: str
    detail: str


@dataclass(frozen=True, slots=True)
class VerificationResult:
    findings: tuple[Finding, ...]
    numbers_checked: int
    numbers_annotated: int

    @property
    def passed(self) -> bool:
        """A warning is not a failure. Only `fail` blocks."""
        return not any(f.severity == "fail" for f in self.findings)

    @property
    def failures(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.severity == "fail")

    @property
    def annotation_coverage(self) -> Decimal | None:
        """Share of numbers the model annotated, or None when there were none.

        None rather than zero, and the distinction is the whole point: zero
        would say the model annotated nothing, which is a claim about the
        model. No numbers at all is a claim about the sentence. The column is
        nullable so the two stay apart in the database as well, which is the
        same rule `alerts.available` and `portfolio_metric.value` follow.
        """
        if self.numbers_checked == 0:
            return None
        return (Decimal(self.numbers_annotated) / Decimal(self.numbers_checked)).quantize(
            Decimal("0.00000001")
        )

    def as_json(self) -> dict[str, object]:
        coverage = self.annotation_coverage
        return {
            "passed": self.passed,
            "numbers_checked": self.numbers_checked,
            "numbers_annotated": self.numbers_annotated,
            # Through serialize like every other decimal leaving the process.
            # str() on a quantized zero gives '0E-8', which is the scientific
            # notation the one-entry-point rule exists to keep out of JSON.
            "annotation_coverage": None if coverage is None else serialize(coverage),
            "findings": [
                {
                    "layer": f.layer,
                    "severity": f.severity,
                    "claim": f.claim,
                    "detail": f.detail,
                }
                for f in self.findings
            ],
        }


# -- L0's values, harvested from the transcript ---------------------------------


def harvest(receipts: Sequence[ToolReceipt]) -> dict[Decimal, list[str]]:
    """Every value a narrative could legitimately quote, mapped to its paths.

    The paths are kept because L3 needs to know *which record* a value came
    from, and because a failure that says "3.2 is not in the transcript" is
    less useful than one that can also say what was.

    What counts as quotable is decided structurally rather than by a per-tool
    field list, which would couple this module to every tool's schema. Two
    rules do most of the work:

      booleans are not numbers, even though Python says `isinstance(True, int)`.
      Letting `True` through would put 1 in the whitelist for every flag in
      every result, and 1 is a number narratives say constantly.

      timestamps are not quantities. `as_of` is an ISO string; harvesting it
      would whitelist the year, the month and the day, so a hallucinated "2026"
      would verify against the clock.

    Everything else is admitted, including identifiers and counts. That is the
    permissive direction on purpose: an id in the whitelist can only cause a
    missed hallucination, never a blocked correct answer.
    """
    values: dict[Decimal, list[str]] = {}

    def record(value: Decimal, path: str) -> None:
        values.setdefault(value, []).append(path)

    for receipt in receipts:
        # The colon is not decoration. A harvested path has to be the same
        # grammar the model writes in an annotation, because both are fed to
        # entity_of and resolve_ref. Built with a dot here instead, everything
        # still ran and the proximity heuristic simply never fired: every path
        # failed to resolve, every owner came back None, and a check that
        # produced no findings looked exactly like a check that found nothing
        # wrong.
        for path, leaf in _walk(receipt.result, ""):
            for value in _numeric_forms(leaf):
                record(value, f"t{receipt.seq}:{path}")

    return values


def _walk(node: object, path: str) -> Iterator[tuple[str, object]]:
    if isinstance(node, Mapping):
        for key, child in node.items():
            yield from _walk(child, _join(path, str(key)))
    elif isinstance(node, (list, tuple)):
        for index, child in enumerate(node):
            yield from _walk(child, _join(path, str(index)))
    else:
        yield path, node


def _join(path: str, part: str) -> str:
    return f"{path}.{part}" if path else part


def _numeric_forms(leaf: object) -> Iterable[Decimal]:
    """Zero, one or two Decimals for a JSON leaf."""
    if isinstance(leaf, bool):
        return ()
    if isinstance(leaf, int):
        return (Decimal(leaf),)
    if isinstance(leaf, Decimal):
        return (leaf,)
    if isinstance(leaf, float):
        # The float zone is risk_model only, but a tool result that has passed
        # through JSON can still carry one. repr() first, per the invariant:
        # Decimal(0.1) is not Decimal('0.1').
        return (Decimal(repr(leaf)),)
    if isinstance(leaf, (datetime, date)):
        return ()
    if not isinstance(leaf, str):
        return ()

    text = leaf.strip()
    if not text:
        return ()
    if _looks_like_timestamp(text):
        return ()

    # "3/5" -- the coverage shape. Both components are quotable ("three of the
    # five you asked about"), and neither is the fraction 0.6.
    fraction = re.fullmatch(r"(\d+)/(\d+)", text)
    if fraction:
        return (Decimal(fraction.group(1)), Decimal(fraction.group(2)))

    try:
        value = Decimal(text.replace(",", ""))
    except InvalidOperation:
        return ()
    return (value,) if value.is_finite() else ()


def _looks_like_timestamp(text: str) -> bool:
    return bool(re.match(r"^\d{4}-\d{2}-\d{2}([T ]|$)", text)) or bool(
        re.match(r"^\d{2}:\d{2}(:\d{2})?$", text)
    )


# -- reading the prose ----------------------------------------------------------

_ANNOTATION_RE = re.compile(
    r"\[(?:t(?P<seq>\d+):(?P<path>[^\]]+)"
    r"|calc:(?P<calc>[^\]]+)"
    r"|pref:(?P<pref>[^\]]+)"
    r"|(?P<est>est))\]"
)


def split_annotations(text: str) -> tuple[str, list[Annotation]]:
    """Remove the provenance markers, remembering where each one was.

    Stripping them first is not tidiness. An annotation body contains digits --
    `[t1:rows.0.change_pct]` has a 1 and a 0 in it -- and extracting numbers
    before removing it would put the tool-call index into the text's own claims
    and then check it against the transcript.

    `pref` is here for that reason and no other. Block 07 section 3.2's
    `[pref:...]` marker is not provenance and this module makes no use of it, but
    it is a marker in the same prose, so a function that did not know it would
    leave it for a reader to see and would read the digits inside its quote as the
    model's own claims. `domain/pref_annotation` owns what is inside one; the
    vocabulary of markers is owned here, once.
    """
    out: list[str] = []
    annotations: list[Annotation] = []
    cursor = 0

    for match in _ANNOTATION_RE.finditer(text):
        out.append(text[cursor : match.start()])
        offset = sum(len(part) for part in out)
        if match.group("seq"):
            annotations.append(
                Annotation("ref", f"t{match.group('seq')}:{match.group('path')}", offset)
            )
        elif match.group("calc"):
            annotations.append(Annotation("calc", match.group("calc"), offset))
        elif match.group("pref"):
            annotations.append(Annotation("pref", match.group("pref"), offset))
        else:
            annotations.append(Annotation("est", "", offset))
        cursor = match.end()

    out.append(text[cursor:])
    return "".join(out), annotations


# English month names, abbreviated and full, for the two date patterns below.
# `Sept` is listed beside `Sep` because both are written; `May` has no long form.
_EN_MONTH = (
    r"Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?"
    r"|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)

# Constructions whose digits are not quantities. Masked with a filler of equal
# length so that every offset recorded above still points where it did.
_NON_FINANCIAL = (
    # ISO date/time, down to the fractional second and the offset. The tail is
    # not thoroughness: every `as_of` this project emits is
    # `2026-08-17T17:02:25.128000+00:00`, and a pattern stopping at the seconds
    # left `.128000+00:00` unmasked -- so a model quoting the timestamp it was
    # given had `128000` read out of it as a quantity, checked against the
    # transcript, and reported as fabricated. Three of the four real
    # misattributions on record came from this one tail.
    re.compile(
        r"\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?"
    ),
    re.compile(r"\d{1,2}:\d{2}(?::\d{2})?"),  # clock time
    re.compile(r"\d{4}" + f"[{zh.CJK_DATE_UNITS[0]}]"),  # 2026 nian
    re.compile(r"\d{1,2}" + f"[{zh.CJK_DATE_UNITS[1:]}]"),  # 8 yue / 14 ri
    # "the past 3 months". The optional counter is what makes this match: the
    # ordinary way to write it puts "ge" between the number and the unit, so a
    # pattern that demands the unit immediately after the digits masks the
    # duration in "3 tian" and misses it in "3 ge yue" -- leaving a bare 3 to be
    # checked against the transcript, which is a false positive on a sentence
    # containing no quantity at all.
    re.compile(
        f"(?:{'|'.join(zh.CJK_PAST)})\\s*\\d+\\s*[{zh.CJK_COUNTERS}\u4e2a]?\\s*"
        f"(?:{zh.CJK_QUARTER}|[{zh.CJK_DURATION_UNITS}{zh.CJK_DATE_UNITS}])"
    ),
    re.compile(f"{zh.CJK_ORDINAL_PREFIX}\\s*\\d+"),  # di 3
    re.compile(f"{zh.CJK_TOP_N}\\s*\\d+\\s*[{zh.CJK_COUNTERS}\u5927]?"),  # qian 5 da
    re.compile(r"\b(?:past|last|next|previous)\s+\d+\s+\w+", re.IGNORECASE),
    re.compile(r"\btop\s+\d+", re.IGNORECASE),
    # The hyphen is not decoration -- it is how the horizon of a risk figure is
    # written. This pattern already admitted "1 day" and "1day", because `\s*`
    # matches nothing, and refused "1-day" for no reason other than that a hyphen
    # is neither a space nor absent. So "1-day 95% value-at-risk" had its 1 read
    # out as a quantity the prose was taken to claim, and reported as fabricated.
    # Same family as the two date defects below and the same cause: punctuation
    # the pattern did not name.
    #
    # An en dash is admitted too, because it is a different codepoint and a model
    # writing typographic prose produces it.
    #
    # Masking a duration that *is* a claim -- "over a 250-day window" -- is the
    # cost, and it is the cost this pattern already paid for the same words
    # unhyphenated. That is the permissive direction this module argues for: a
    # missed hallucination, never a blocked correct answer.
    re.compile(
        r"\b\d+\s*[-\u2013]?\s*"
        r"(?:days?|weeks?|months?|years?|quarters?|hours?|minutes?)\b",
        re.I,
    ),
    # The **day** of an English date written with a month name, in both orders.
    # Nothing above reached it: the ISO pattern needs the hyphens, and the
    # bare-year pattern below only ever took the year -- so in "Aug 18, 2026" the
    # 18 was extracted as a quantity the prose was taken to claim, and checked
    # against the transcript. A model picks whichever spelling it likes, so all of
    # them are here.
    #
    # The year is deliberately *not* part of these patterns. It is masked by the
    # bare-year pattern below, which handles it in every format, and folding it in
    # here would be a second rule for the same thing that could drift.
    #
    # `\b` after the month name is load-bearing rather than tidy: without it
    # `Mar(?:ch)?` matches the "Mar" inside "Market", and "Marked 5 rows" loses its
    # 5. Worse, "Decreased 3.2%" masks "Decreased 3" and leaves ".2%" behind, so
    # the claim silently becomes 0.2 rather than disappearing.
    re.compile(rf"\b(?:{_EN_MONTH})\b\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b", re.IGNORECASE),
    re.compile(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_EN_MONTH})\b", re.IGNORECASE),
    # A bare four-digit year. The guards either side are not decoration: `\b`
    # alone treats a decimal point as a boundary, so "1900.01" had its leading
    # four digits masked as a year and the verifier went on to check the
    # remaining "01" against the transcript. Every price and portfolio value
    # between 1900 and 2099 was affected. A property test found it; none of the
    # hand-written cases used a number in that range, and none would have.
    #
    # The trailing guard asks whether a **digit** follows the separator, not
    # whether a separator follows at all, and that distinction is the whole defect
    # it used to have. As `(?![\d.,])` it excluded a year followed by any "." or
    # "," -- so "the window ends Aug 18, 2026." was never masked, its year was read
    # as a quantity, and a correct answer was withheld because 2026 disagreed with
    # the figure the nearest citation pointed at. A year ending a sentence or a
    # clause is the ordinary way to write one, so this was not an exotic shape; it
    # was punctuation deciding whether the rule applied at all.
    #
    # Both requirements are real and they stop conflicting once stated this way:
    # "1900.01" and "1950,000" have a digit after the separator and are numbers,
    # while "2026." and "2026," do not and are years.
    re.compile(f"(?<![\\d.,{re.escape(CURRENCY)}])" + r"(?:19|20)\d{2}(?!\d)(?![.,]\d)"),
)


def mask_non_financial(text: str) -> str:
    masked = text
    for pattern in _NON_FINANCIAL:
        masked = pattern.sub(lambda m: "#" * len(m.group(0)), masked)
    return masked


# Characters a model may write where arithmetic means "minus". Found by running a
# second provider: DeepSeek writes U+2212, the true minus sign, where Gemini writes
# an ASCII hyphen -- so a sign class of `[-+]` read its negative amounts as
# positive. The consequence was mild only by luck: `renderings` already tolerates a
# sign carried by the verb ("fell 3.2%" against a stored -0.032), so the figure
# still verified. What it lost was the claim's own sign, which is what a finding
# quotes back and what a reader of `verification_failures` sees.
#
# U+FF0D is the full-width form, which belongs to the same keyboard as the CJK
# vocabulary this module already reads.
_MINUS_SIGNS = "\u2212\uff0d"  # true minus, full-width hyphen-minus
# A set, not the string, and the difference is not stylistic. `sign` is an
# optional regex group, so it is `""` for every unsigned number -- and `"" in
# "<two chars>"` is True, because that is a substring test. Written against the
# string, this function returned "-" for every number in every answer, flipping
# the sign of every positive figure in the codebase.
#
# Nothing failed. `renderings` tolerates a sign carried by the verb, so 305.86 and
# -305.86 are the same claim to it, and 706 tests passed with every number negated.
# Found by extracting from "a range of 3-5 names" and noticing the 3 came back as
# -3. The lesson is the one Unit 9 already paid for: a test that passes for a
# reason unrelated to what it checks is worse than one that fails.
_MINUS_SET = frozenset(_MINUS_SIGNS)


def _ascii_sign(sign: str) -> str:
    """A sign `Decimal` will accept. It parses neither U+2212 nor U+FF0D."""
    return "-" if sign in _MINUS_SET else sign


_NUMBER_RE = re.compile(
    f"(?P<currency>[{re.escape(CURRENCY)}]\\s*)?"
    f"(?P<sign>[-+{_MINUS_SIGNS}]?)"
    r"(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    # The whitespace is inside the optional group, not before it. Written as
    # `\s*(unit)?` the run of spaces matches even when no unit follows, so a
    # number at the end of a word takes the following space into its span --
    # and since an annotation is bound to the number whose span ends where the
    # marker begins, every annotation then binds to nothing at all.
    f"(?:\\s*(?P<unit>%|{zh.CJK_PERCENTAGE_POINT}|[{''.join(zh.CJK_SCALES)}]"
    f"|{zh.CJK_TENTH}|{zh.CJK_TIMES}))?"
)

_CJK_NUMBER_RE = re.compile(
    f"(?P<digits>[{''.join(zh.CJK_DIGITS)}{''.join(zh.CJK_SMALL_UNITS)}]+)"
    f"(?P<unit>{zh.CJK_PERCENTAGE_POINT}|{zh.CJK_TENTH}|{zh.CJK_TIMES})"
)


def extract_numbers(text: str, *, mask: bool = True) -> list[TextNumber]:
    """Every quantity the prose claims, with the precision it claimed it to.

    `mask=False` is the stricter reading, and it exists for one caller with the
    opposite bias. `mask_non_financial` is deliberately permissive -- the comments
    on `_NON_FINANCIAL` argue for "a missed hallucination, never a blocked correct
    answer", because an answer is checked against a transcript and a date that
    looks like a quantity would withhold a correct sentence.

    A compaction summary has no transcript. It carries no receipts and can carry
    none, so **every** digit in one is unsourced by construction and the masking
    that protects an answer is a hole in a summary: "the value on 2026-08-26" is
    exactly as unanchored as "the value of $412,880.14", and the first is what a
    model writes when told not to write the second. So `domain/summary` asks for
    the unmasked reading and this stays one scanner rather than two -- the sign,
    currency and scale handling here was hardened by four recorded
    misattributions and a second copy would not have any of it.
    """
    masked = mask_non_financial(text) if mask else text
    found: list[TextNumber] = []

    for match in _NUMBER_RE.finditer(masked):
        digits = match.group("digits").replace(",", "")
        try:
            value = Decimal(_ascii_sign(match.group("sign")) + digits)
        except InvalidOperation:  # pragma: no cover - the regex forbids it
            continue
        places = len(digits.partition(".")[2])
        unit = match.group("unit")
        value, places, kind = _apply_unit(value, places, unit)
        if kind == "none" and match.group("currency"):
            kind = "currency"
        found.append(
            TextNumber(
                value=value,
                places=places,
                raw=match.group(0).strip(),
                start=match.start(),
                end=match.end(),
                unit=kind,
            )
        )

    for match in _CJK_NUMBER_RE.finditer(masked):
        parsed = zh.parse_cjk_integer(match.group("digits"))
        if parsed is None:
            continue
        value, places, kind = _apply_unit(Decimal(parsed), 0, match.group("unit"))
        found.append(
            TextNumber(
                value=value,
                places=places,
                raw=match.group(0),
                start=match.start(),
                end=match.end(),
                unit=kind,
            )
        )

    return sorted(found, key=lambda n: n.start)


def _apply_unit(
    value: Decimal, places: int, unit: str | None
) -> tuple[Decimal, int, Literal["none", "percent", "scale", "currency"]]:
    """Fold a written unit into the value, and into the precision it implies."""
    if unit is None:
        return value, places, "none"
    if unit == "%" or unit == zh.CJK_PERCENTAGE_POINT:
        return value, places, "percent"
    if unit == zh.CJK_TENTH:
        # "three cheng" is thirty percent. One tenth per cheng, so the value is
        # a percentage once multiplied by ten.
        return value * 10, places, "percent"
    if unit == zh.CJK_TIMES:
        return value, places, "none"
    scale = zh.scale_of(unit)
    if scale is not None:
        # A decimal place at the myriad scale is a claim to the nearest
        # thousand, not to the nearest tenth. Subtracting the exponent is what
        # keeps the tolerance honest in both directions.
        exponent = len(str(int(scale))) - 1
        return value * scale, places - exponent, "scale"
    return value, places, "none"


# -- tolerance ------------------------------------------------------------------

# Every unit transform a tool value may legitimately undergo on its way into a
# sentence. A ratio written as a percentage is the common one and is worth 100x;
# the myriad scales are the Chinese equivalent.
_TRANSFORMS = (
    Decimal(1),
    Decimal(100),
    Decimal("0.01"),
    Decimal("0.0001"),
    Decimal("0.00000001"),
)


def renderings(raw: Decimal, places: int) -> set[Decimal]:
    """Every value `raw` may legitimately appear as, at a stated precision.

    Both roundings are admitted. Half-even is what Python does and half-up is
    what a person does, and a verifier is not the place to litigate which the
    model used -- the difference only ever shows up on an exact tie, and
    rejecting a correct sentence over one is the expensive mistake.

    The sign is dropped as well as kept. "AAPL fell 3.2%" carries the direction
    in the verb, so a stored -0.032 is faithfully written as a positive 3.2.
    """
    out: set[Decimal] = set()
    for factor in _TRANSFORMS:
        try:
            scaled = raw * factor
        except (InvalidOperation, DivisionByZero):  # pragma: no cover
            continue
        for value in (scaled, -scaled):
            for rounding in (ROUND_HALF_UP, ROUND_HALF_EVEN):
                out.add(_quantize(value, places, rounding))
    return out


def _quantize(value: Decimal, places: int, rounding: str) -> Decimal:
    exponent = Decimal(1).scaleb(-places)
    try:
        return value.quantize(exponent, rounding=rounding)
    except InvalidOperation:
        return value


def grounded(number: TextNumber, values: Iterable[Decimal]) -> bool:
    target = _quantize(number.value, number.places, ROUND_HALF_UP)
    return any(target in renderings(value, number.places) for value in values)


# -- L2: recomputation ----------------------------------------------------------

CALC_OPERATORS = frozenset({"div", "sub", "add", "mul", "pct", "sum", "max", "min"})


class CalcError(ValueError):
    """A `[calc:...]` expression could not be evaluated.

    Not an exception the caller handles: it becomes a Finding. A malformed
    derivation is a verification failure like any other, and crashing the turn
    on one would be the model dictating control flow.
    """


def evaluate_calc(expression: str, receipts: Sequence[ToolReceipt]) -> Decimal:
    """Recompute a derivation in Decimal.

    The operators are a fixed allowlist and this is a hand-written parser, not
    an expression evaluator. Block 04 rules out the general case twice over:
    a sandbox is a liability, and a grammar you cannot enumerate is a grammar
    you cannot test.
    """
    tokens = _tokenize(expression)
    value, rest = _parse(tokens, receipts)
    if rest:
        raise CalcError(f"trailing tokens in calc: {expression!r}")
    return value


def _tokenize(expression: str) -> list[str]:
    return [t for t in re.findall(r"[(),]|[^\s(),]+", expression) if t.strip()]


def _parse(tokens: list[str], receipts: Sequence[ToolReceipt]) -> tuple[Decimal, list[str]]:
    if not tokens:
        raise CalcError("empty calc expression")

    head, rest = tokens[0], tokens[1:]

    if rest and rest[0] == "(":
        if head not in CALC_OPERATORS:
            raise CalcError(f"unknown calc operator {head!r}; allowed: {sorted(CALC_OPERATORS)}")
        args, rest = _parse_args(rest[1:], receipts)
        return _apply(head, args), rest

    return _atom(head, receipts), rest


def _parse_args(
    tokens: list[str], receipts: Sequence[ToolReceipt]
) -> tuple[list[Decimal], list[str]]:
    args: list[Decimal] = []
    while True:
        if not tokens:
            raise CalcError("unclosed calc expression")
        if tokens[0] == ")":
            return args, tokens[1:]
        if tokens[0] == ",":
            tokens = tokens[1:]
            continue
        value, tokens = _parse(tokens, receipts)
        args.append(value)


def _atom(token: str, receipts: Sequence[ToolReceipt]) -> Decimal:
    if token.startswith("t") and ":" in token:
        return resolve_ref(token, receipts)
    try:
        return Decimal(token.replace(",", ""))
    except InvalidOperation as exc:
        raise CalcError(f"not a number or tool reference: {token!r}") from exc


def _apply(operator: str, args: list[Decimal]) -> Decimal:
    if operator in {"add", "sub", "mul", "div", "pct"} and len(args) != 2:
        raise CalcError(f"{operator} takes exactly 2 arguments, got {len(args)}")
    if operator in {"sum", "max", "min"} and not args:
        raise CalcError(f"{operator} takes at least 1 argument")

    if operator == "add":
        return args[0] + args[1]
    if operator == "sub":
        return args[0] - args[1]
    if operator == "mul":
        return args[0] * args[1]
    if operator in {"div", "pct"}:
        if args[1] == 0:
            # A share of nothing is not zero, and it is not an error in the
            # transcript either -- it is a sentence that should not have been
            # written. Reported, never silently rendered as 0%.
            raise CalcError(f"{operator} by zero")
        quotient = args[0] / args[1]
        return quotient * 100 if operator == "pct" else quotient
    if operator == "sum":
        return sum(args, Decimal(0))
    if operator == "max":
        return max(args)
    return min(args)


# -- references and entities ----------------------------------------------------


class RefError(ValueError):
    """A `[t1:path]` did not point at anything."""


def resolve_ref(ref: str, receipts: Sequence[ToolReceipt]) -> Decimal:
    node = _resolve_node(ref, receipts)
    forms = tuple(_numeric_forms(node))
    if not forms:
        raise RefError(f"{ref} points at {node!r}, which is not a number")
    return forms[0]


def _resolve_node(ref: str, receipts: Sequence[ToolReceipt]) -> object:
    head, _, path = ref.partition(":")
    if not re.fullmatch(r"t\d+", head):
        raise RefError(f"malformed tool reference {ref!r}")
    seq = int(head[1:])
    for receipt in receipts:
        if receipt.seq == seq:
            return _follow(receipt.result, path, ref)
    raise RefError(f"{ref} names tool call {seq}, which did not happen")


def _follow(node: object, path: str, ref: str) -> object:
    for part in path.split("."):
        if isinstance(node, Mapping) and part in node:
            node = node[part]
        elif isinstance(node, (list, tuple)) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            raise RefError(f"{ref}: no such path")
    return node


# Fields a record may name itself with, most specific first.
_ENTITY_FIELDS = ("symbol", "display_symbol", "name", "rule_key")


def entity_of(ref: str, receipts: Sequence[ToolReceipt]) -> str | None:
    """The symbol the annotated record belongs to, if it names one.

    Walks up the path rather than down: `t1.quotes.0.price` is a price, and the
    thing it belongs to is named one level above it.
    """
    head, _, path = ref.partition(":")
    parts = path.split(".")
    for depth in range(len(parts) - 1, -1, -1):
        try:
            node = _resolve_node(f"{head}:{'.'.join(parts[:depth])}" if depth else head, receipts)
        except RefError:
            continue
        if isinstance(node, Mapping):
            for candidate in _ENTITY_FIELDS:
                value = node.get(candidate)
                if isinstance(value, str) and value:
                    return value
    return None


# Words that make a bare number an amount of money. Not an attempt at natural
# language understanding -- it only has to be good enough that marking a
# fabricated portfolio value as an estimate is harder than writing it plainly,
# and anything it misses is still checked against the whitelist unless the
# model spent an [est] on it.
_MONEY_CONTEXT = re.compile(
    # Words that name money, not words that name things which have money.
    # "holdings" and "portfolio" belong to the second group: "7 holdings" is a
    # count, and listing them here refused an [est] on exactly the qualitative
    # number the marker exists for. "worth" already catches "the portfolio is
    # worth 47000", which is the claim being guarded against.
    r"\b(?:worth|valued|value|balance|amount|cost|USD|CNY|HKD|EUR|GBP"
    r"|dollars?|yuan|cash)\b"
    "|[\u5143\u91d1\u989d\u5e02\u503c\u603b\u503c\u4f59\u989d]",  # yuan/amount/value/total/balance
    re.IGNORECASE,
)


def _reads_as_money(text: str, number: TextNumber) -> bool:
    """Does the writing around this number make it an amount of money?

    Deliberately *not* clipped to the number's own line, unlike `entities_near`
    below, and the asymmetry is the point. This window decides whether to **refuse**
    an `[est]`, so narrowing it removes refusals -- it would let a bare
    "Portfolio total:" on one line excuse an estimated amount on the next. The other
    window decides whether to **raise** an attribution failure, so narrowing it
    removes findings. Same number of characters, opposite consequences, so they do
    not get to share a rule.
    """
    left = max(0, number.start - ENTITY_WINDOW)
    window = text[left : number.end + ENTITY_WINDOW]
    return bool(_MONEY_CONTEXT.search(window)) or any(mark in window for mark in CURRENCY)


def entities_near(text: str, number: TextNumber, known: Iterable[str]) -> list[str]:
    """Entity names mentioned near a number, within its own line.

    The line boundary is not tidiness: without it this withheld a wholly correct
    answer. A second provider writes structured lists where the first wrote prose,
    and the last figure of a record sits a few characters before the *next*
    record's heading:

        - Portfolio weight: 68.9%[t1:positions.0.weight]

        **BTCUSDT (Bitcoin)**

    Every citation there is right. But "AAPL" was two hundred characters back,
    outside the window, while "BTCUSDT" was inside it -- so L3 read a correctly
    cited number as attributed to the wrong instrument and blocked the run. The
    heading of the next section is not what the sentence is about.

    Clipping can only ever *remove* an entity from consideration, so it cannot
    invent a **blocking** finding: the annotated check tests
    `nearby and owner not in nearby`, and a shorter list is emptier, never wronger.

    It can add a *warning*, and that is worth saying rather than glossing.
    `_proximity_warning` wants exactly one nearby name and returns early on two, so
    narrowing a two-entity window down to one enables a branch that used to be
    skipped. The warning it then emits is the correct one -- one name beside a value
    that belongs to another record is precisely what that heuristic is for -- and it
    never blocks. But "clipping only removes findings" would be the tidier sentence
    and the false one, and this module has already had to correct a docstring that
    claimed more than the arithmetic did.
    """
    line_start = text.rfind("\n", 0, number.start) + 1
    line_end = text.find("\n", number.end)
    if line_end == -1:
        line_end = len(text)
    left = max(line_start, number.start - ENTITY_WINDOW)
    right = min(line_end, number.end + ENTITY_WINDOW)
    window = text[left:right]
    return [name for name in known if name and name in window]


# -- the check ------------------------------------------------------------------


def verify(text: str, receipts: Sequence[ToolReceipt]) -> VerificationResult:
    """Check `text` against the transcript. Reports; never rewrites."""
    clean, annotations = split_annotations(text)
    numbers = extract_numbers(clean)
    values = harvest(receipts)
    known_entities = _known_entities(receipts)

    findings: list[Finding] = []
    by_number = _attach(numbers, annotations)

    annotated = 0
    for number in numbers:
        attached = by_number.get(number.start, ())
        bound = _bind(clean, number, attached, receipts)
        findings.extend(_check_one(clean, number, bound, receipts, values, known_entities))
        if bound:
            annotated += 1

    return VerificationResult(
        findings=tuple(findings),
        numbers_checked=len(numbers),
        numbers_annotated=annotated,
    )


def _attach(
    numbers: Sequence[TextNumber], annotations: Sequence[Annotation]
) -> dict[int, tuple[Annotation, ...]]:
    """Bind each annotation to the number it follows.

    A marker sits immediately after its number, so the owner is the last number
    ending at or before the marker's offset. An annotation that follows no
    number at all is dropped rather than guessed at.

    `pref` markers are excluded before that runs. One is not a claim about the
    number it happens to follow, and binding it would count that number as
    annotated -- which is `numbers_annotated`, the input to L2 and L3. A
    preference proposal would then be scoring an unsourced figure as sourced.
    """
    attached: dict[int, list[Annotation]] = {}
    for annotation in annotations:
        if annotation.kind == "pref":
            continue
        owner = None
        for number in numbers:
            if number.end <= annotation.offset:
                owner = number
            else:
                break
        if owner is not None:
            attached.setdefault(owner.start, []).append(annotation)
    return {start: tuple(items) for start, items in attached.items()}


def _bind(
    text: str,
    number: TextNumber,
    attached: Sequence[Annotation],
    receipts: Sequence[ToolReceipt],
) -> tuple[Annotation, ...]:
    """Which of the markers `_attach` bound to this number are about it?

    `_attach` binds a marker to the nearest preceding number with no bound on the
    distance, and that is deliberately loose -- measured against real traffic, a
    fifth of well-formed markers sit one space after their number rather than
    flush against it, so demanding adjacency would discard them. What the
    looseness costs is that a marker written for something that is *not* a
    quantity walks backwards and steals the last number it finds, and the number
    is then checked against a citation that was never about it. Every
    verification failure on record is that shape:

        BTCUSDT is trading at 61340[t1:quotes.0.price] USD[t1:quotes.0.currency]

    A correct answer, withheld, because the marker on "USD" was read as a second
    claim about 61340. The model was doing the right thing -- citing where the
    currency came from -- and the grammar has no way to say it.

    So the filter is on what the marker points at, not on how far away it sits:

    - a `ref` resolving to a non-numeric leaf (a currency code, an `as_of`) is
      not a claim about a number, and the number reverts to the unannotated
      path, where it is still checked against the whitelist. Dropping a citation
      can only move a number to a *different* check, never past one.
    - a `ref` that does not resolve at all is kept and fails. That is a
      fabricated citation, which is the thing this layer exists to catch, and
      "it did not resolve" must never be a way to be excused.

    `est` is the one kind where distance is consulted, and only as a tiebreak.
    Because `est` switches comparison off, a stolen one excuses a number it was
    not written for -- so a word-separated `est` is dropped **when the number
    already carries a surviving citation**, which is the case where it is
    demonstrably about something else.

    The condition is not decoration. Dropping a word-separated `est`
    unconditionally reintroduces exactly the defect this function exists to
    remove: "Around 7 holdings[est] look unusual" is a correct qualitative
    sentence, the marker is what excuses the 7 from comparison, and dropping it
    sends a number that was never in any tool result to the whitelist and
    withholds the answer. With the condition, that sentence keeps its `est` --
    there is nothing else vouching for the 7 -- while `"worth 82586.03[t1:...]
    today[est]"` loses the stray one and is checked against its ref.

    Nor is `calc` given a distance rule at all, which is the sharper asymmetry:
    dropping an `est` can only ever tighten the check, while dropping a `calc`
    sends a derived value to a whitelist that cannot reach it and fails a correct
    answer.
    """
    kept = [a for a in attached if a.kind != "est" and _cites_a_number(a, receipts)]
    ambiguous = _ambiguous_offsets(kept, receipts)
    if ambiguous:
        kept = [a for a in kept if not (a.kind == "ref" and a.offset in ambiguous)]
    # After the ambiguity filter, so `est`'s "already carries a citation" test asks
    # about the citations that survive. A number whose only refs were ambiguous
    # carries none, which is exactly the case that condition exists for.
    kept.extend(
        a
        for a in attached
        if a.kind == "est" and not (kept and _separated_by_a_word(text, number, a))
    )
    return tuple(kept)


def _ambiguous_offsets(
    kept: Sequence[Annotation], receipts: Sequence[ToolReceipt]
) -> frozenset[int]:
    """Offsets where several refs make *different* claims about one number.

    `split_annotations` records an offset into the cleaned text, so two markers
    written back to back get the identical offset and `_attach` hands both to the
    same number -- there is no consumption rule, and none would help, because the
    grammar genuinely does not say which number the earlier marker was for. A model
    asked for a marker "immediately after" its number writes this when it cites two
    figures in one clause:

        About $30,000 of the $100,000 total[t1:...market_value][t1:total_value]

    and the first ref was then checked against 100,000 and reported as a
    disagreement. A correct answer, withheld -- the same shape as the currency
    marker above, one grammatical level up.

    The filter stays on **what the marker points at**, per `_bind`'s own rule, and
    the observation is arithmetic rather than positional: two refs resolving to
    *different* values cannot both be claims about one number, because a number has
    one value. At most one is about it, and nothing says which, so the provenance is
    ambiguous rather than wrong. The number reverts to the unannotated path where it
    is still checked against the whitelist -- dropping a citation moves a number to
    a different check, never past one, which is what makes this safe.

    Two exemptions, both load-bearing:

    - **Refs that agree are kept.** Two tools reporting one figure is a real shape
      and there is nothing ambiguous about it.
    - **If any ref in the group does not resolve, the whole group is kept and
      fails.** A fabricated citation is the thing this layer exists to catch, and
      standing beside a disagreement must never become a way to be excused --
      skipping the unresolvable one while judging ambiguity would drop it with the
      rest and send the number to a whitelist that finds it. This is the rule
      `_bind` states for a lone ref, applied to a group.
    """
    by_offset: dict[int, list[Annotation]] = {}
    for annotation in kept:
        if annotation.kind == "ref":
            by_offset.setdefault(annotation.offset, []).append(annotation)

    ambiguous: set[int] = set()
    for offset, group in by_offset.items():
        if len(group) < 2:
            continue
        claimed: set[frozenset[Decimal]] = set()
        for annotation in group:
            try:
                node = _resolve_node(annotation.payload, receipts)
            except RefError:
                claimed.clear()  # a fabricated citation: this group must still fail
                break
            claimed.add(frozenset(_numeric_forms(node)))
        if len(claimed) > 1:
            ambiguous.add(offset)
    return frozenset(ambiguous)


def _cites_a_number(annotation: Annotation, receipts: Sequence[ToolReceipt]) -> bool:
    if annotation.kind != "ref":
        return True
    try:
        node = _resolve_node(annotation.payload, receipts)
    except RefError:
        return True
    return bool(tuple(_numeric_forms(node)))


def _separated_by_a_word(text: str, number: TextNumber, annotation: Annotation) -> bool:
    """Is there a letter or a digit between the number and the marker?

    Punctuation and whitespace do not separate: `(-3.43%),[est]` is still about
    that number, and both shapes occur.
    """
    return any(char.isalnum() for char in text[number.end : annotation.offset])


def _check_one(
    text: str,
    number: TextNumber,
    annotations: tuple[Annotation, ...],
    receipts: Sequence[ToolReceipt],
    values: Mapping[Decimal, list[str]],
    known_entities: Sequence[str],
) -> Iterator[Finding]:
    """Check one number. `annotations` is what `_bind` let through, not
    everything `_attach` bound -- so an empty tuple here means the number has no
    citation *about it*, whether or not a marker landed on it."""
    kinds = {a.kind for a in annotations}

    if "est" in kinds:
        # Block 04 permits [est] on qualitative statements only. An estimated
        # return or an estimated amount is the exact claim the product boundary
        # forbids being vague about, and [est] is the one marker that switches
        # comparison off -- so a gap in this test is a gap in the whole check.
        #
        # The unit alone is not enough to find one. "worth 47000[est]" carries
        # no currency mark, so its unit is `none`, and testing only the unit
        # let the single most valuable thing to fake through unexamined. The
        # sentence around the number has to be read too.
        if number.unit in {"percent", "currency"} or _reads_as_money(text, number):
            yield Finding(
                "L1",
                "fail",
                number.raw,
                "[est] is not permitted on a monetary amount or a rate of return",
            )
        return

    for annotation in annotations:
        if annotation.kind == "calc":
            yield from _check_calc(number, annotation, receipts, values)
        elif annotation.kind == "ref":
            yield from _check_ref(text, number, annotation, receipts, values, known_entities)

    if not annotations:
        if not grounded(number, values):
            yield Finding(
                "L1",
                "fail",
                number.raw,
                "no tool result contains this value"
                if values
                else "no tool was called, so no number in this answer has a source",
            )
        else:
            yield from _proximity_warning(text, number, values, receipts, known_entities)


def _check_calc(
    number: TextNumber,
    annotation: Annotation,
    receipts: Sequence[ToolReceipt],
    values: Mapping[Decimal, list[str]],
) -> Iterator[Finding]:
    try:
        computed = evaluate_calc(annotation.payload, receipts)
    except (CalcError, RefError) as exc:
        yield Finding("L2", "fail", number.raw, f"{exc}{_where_it_lives(number, values)}")
        return
    if not grounded(number, (computed,)):
        yield Finding(
            "L2",
            "fail",
            number.raw,
            f"recomputing {annotation.payload} gives {computed}, not {number.value}",
        )


def _check_ref(
    text: str,
    number: TextNumber,
    annotation: Annotation,
    receipts: Sequence[ToolReceipt],
    values: Mapping[Decimal, list[str]],
    known_entities: Sequence[str],
) -> Iterator[Finding]:
    try:
        referenced = resolve_ref(annotation.payload, receipts)
    except RefError as exc:
        yield Finding("L1", "fail", number.raw, f"{exc}{_where_it_lives(number, values)}")
        return

    if not grounded(number, (referenced,)):
        yield Finding(
            "L1",
            "fail",
            number.raw,
            f"{annotation.payload} holds {referenced}, not {number.value}"
            f"{_where_it_lives(number, values)}",
        )
        return

    owner = entity_of(annotation.payload, receipts)
    if owner is None:
        return
    nearby = entities_near(text, number, known_entities)
    if nearby and owner not in nearby:
        # L3 proper: the model told us which record it meant, and the sentence
        # is about a different one. This is the attribution error, and with an
        # annotation present it is not a guess.
        yield Finding(
            "L3",
            "fail",
            number.raw,
            f"{annotation.payload} belongs to {owner}, but the sentence names {nearby[0]}",
        )


def _proximity_warning(
    text: str,
    number: TextNumber,
    values: Mapping[Decimal, list[str]],
    receipts: Sequence[ToolReceipt],
    known_entities: Sequence[str],
) -> Iterator[Finding]:
    """The unannotated attribution check. Warns, and never blocks.

    A Chinese coordinate clause -- "MSFT fell 1.1%, AAPL fell 3.2%" -- puts two
    entities within a few characters of both numbers, and this heuristic guesses
    wrong on it. That is precisely why it is a warning: a false positive on the
    blocking path gets the whole feature switched off, and then nothing is
    checked at all.
    """
    nearby = entities_near(text, number, known_entities)
    if len(nearby) != 1:
        return

    owners = {
        entity
        for path in _paths_for(number, values)
        for entity in (entity_of(path, receipts),)
        if entity
    }
    if owners and nearby[0] not in owners:
        yield Finding(
            "L3",
            "warn",
            number.raw,
            f"value appears under {sorted(owners)}, but the sentence names {nearby[0]}"
            " -- unannotated, so this is a suspicion rather than a finding",
        )


# How many paths a repair message will name. Three is enough to disambiguate and
# short enough to stay a sentence; a value like 0 or 1 occurs all over a result
# and listing every path would bury the finding it is attached to.
_MAX_PATHS_NAMED = 3


def _where_it_lives(number: TextNumber, values: Mapping[Decimal, list[str]]) -> str:
    """Where the number the model actually wrote can be found, if anywhere.

    The turn gets exactly one correction retry, so a finding that says only "that
    citation is wrong" spends it on a guess. When the figure itself is sound and
    only the path is off by a field -- which is the common shape, because the
    interesting fields sit beside each other in the same record -- naming the
    real path makes the repair a single edit.

    This reports; it does not repair. The model still has to rewrite the sentence
    and the rewrite is verified again from scratch. And the hint only exists when
    the value is genuinely in the transcript, so it can never help a fabricated
    number find a home: for an invented figure `_paths_for` is empty and the
    finding says nothing extra.

    `harvest` writes its paths in the annotation grammar, `t1:quotes.0.price`,
    so what is quoted here is pasteable as-is.
    """
    paths = _paths_for(number, values)
    if not paths:
        return ""
    named = sorted(paths)[:_MAX_PATHS_NAMED]
    rest = len(paths) - len(named)
    more = f" and {rest} other place{'s' if rest > 1 else ''}" if rest else ""
    return f"; the value you wrote is at {', '.join(named)}{more}"


def _paths_for(number: TextNumber, values: Mapping[Decimal, list[str]]) -> list[str]:
    return [
        path
        for value, paths in values.items()
        if grounded(number, (value,))
        for path in paths
    ]


def _known_entities(receipts: Sequence[ToolReceipt]) -> list[str]:
    """Things a value can belong to, harvested from the fields that name one.

    The field filter is `_ENTITY_FIELDS`, the same tuple `entity_of` reads, and
    the two halves of L3 sharing one definition of "entity" is the whole point.
    Harvesting every capitalized leaf instead looked more thorough and was
    strictly worse: a quote result carries `currency: "USD"` and
    `exchange: "CRYPTO"`, neither of which `entity_of` can ever return, so a
    sentence that wrote the currency after the amount -- which is how money is
    written -- had an "entity" beside the number that the owner could not match.
    The first real chat turn produced exactly that: "belongs to BTCUSDT, but the
    sentence names USD", blocking, on an answer that was correct.

    A false positive on the blocking path is the expensive kind. It withholds a
    good answer, and the first fix anyone reaches for is to switch the layer off.
    """
    names: list[str] = []
    for receipt in receipts:
        for path, leaf in _walk(receipt.result, ""):
            if path.rsplit(".", 1)[-1] not in _ENTITY_FIELDS:
                continue
            if isinstance(leaf, str) and re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", leaf):
                names.append(leaf)
    # Longest first, so that a window containing "BRK.B" does not match "BRK".
    return sorted(set(names), key=len, reverse=True)


# -- the notification check -----------------------------------------------------
#
# A second entry point, for prose that had no tools to cite. `verify` above
# grounds a number in a tool transcript; this grounds it in a string that is
# already going out -- the rendered notification body. Block 07 section 1.6 calls
# it a degenerate subset check, and the degeneracy is the point: "do not invent a
# number" becomes "do not introduce any number", which is both stronger and
# smaller.
#
# The two are not interchangeable, and the difference is the tolerance. `grounded`
# admits x100, x0.01 and the myriad scales, both signs and both roundings, which
# is right when the model read a ratio out of JSON and wrote it as a percentage.
# Here the source is already formatted for a person, so a scale change is not a
# rendering choice -- it is a different number. 0.2731 against a body reading
# 27.31% is refused.

# Phrasings that would make a notification an instruction. Deliberately narrow:
# imperative and predictive forms, not a sentiment list.
#
# Narrow because this is the one blocking check on a channel with no undo, and
# both errors are not equal. A false negative publishes advice in an email; a
# false positive drops a paragraph the notification never needed. So the list
# leans toward refusing -- and toward refusing on shapes a person would only
# write on purpose.
#
# Two entries are narrowed rather than absent, and both were narrowed by a test
# that caught them refusing a good sentence.
#
# `expect` is absent on its own and `expected to` is present, because `es95_1d`
# renders as "Expected shortfall (95%, 1 day)". Banning the bare verb would
# refuse a paragraph for naming one of the metrics the alert is about.
#
# `forecast` is absent on its own for a different reason: the noun and the verb
# are spelled identically, so the bare word refuses "this is not a forecast" --
# a *denial* of the thing being guarded against, and the likeliest way the word
# appears at all given a prompt that rules forecasting out. `predict` needs no
# such care, because a word boundary does not match inside "prediction".
#
# Both are the same class of false positive, and it is the expensive class: it
# withholds a correct paragraph, and the first fix anybody reaches for is to
# switch the check off rather than to narrow one phrase.
#
# English only, because the notification body is English. The Chinese equivalents
# belong with Block 08's regime 3, where the doc puts them, and where the channel
# they guard is a pulled one.
DIRECTIONAL_PHRASES: tuple[str, ...] = (
    "recommend",
    "recommendation",
    "you should",
    "should consider",
    "we suggest",
    "suggest you",
    "advise",
    "buy",
    "sell",
    "take profit",
    "cut losses",
    "cut your losses",
    "trim your",
    "add to your position",
    # The gerund forms, and multiword only. Block 07 section 3.5 names one sentence
    # as the trap this whole check exists for -- "you hold RTX, which is defence;
    # consider selling" -- and writing the adversarial case for it is what showed
    # the set did not catch it: `\bsell\b` does not match *selling*, so the bare
    # verbs above pass the exact phrasing the section warns about.
    #
    # Not the bare gerunds, for the reason `rebalance` is not `rebalancing`: "selling
    # in July reduced the position" is a statement of what happened and one of the
    # things a report is for. What makes these instructions is the verb in front.
    #
    # Both forms of that verb, spelled out. "worth considering exiting" is as much an
    # instruction as "consider exiting", and a word boundary does not reach from
    # `consider` across the `ing`, so a list holding one form and not the other is a
    # defence with a hole in it -- which is the whole lesson of the bare verbs above.
    # Ten literals rather than a pattern, because this list is closed and every entry
    # in it is exercised by a test that iterates the tuple.
    "consider selling",
    "considering selling",
    "consider buying",
    "considering buying",
    "consider trimming",
    "considering trimming",
    "consider reducing",
    "considering reducing",
    "consider exiting",
    "considering exiting",
    # The bare verbs only. `rebalance`, `reallocate` and `diversify` as
    # imperatives are instructions; their noun forms are how a *denial* reads
    # ("does not indicate a need for reallocation"), and a word boundary does
    # not match inside "reallocation", "rebalancing" or "diversification". Added
    # after a live paragraph used one of those nouns, which showed the verbs were
    # missing rather than that the nouns should be caught.
    "rebalance",
    "reallocate",
    "diversify",
    "expected to",
    "we expect",
    "we forecast",
    "forecast that",
    "predict",
    "likely to",
    "poised to",
    "will rise",
    "will fall",
    "will continue",
    "rebound",
    "oversold",
    "overbought",
    "bottomed",
    "price target",
    "target price",
)

_DIRECTIONAL_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(phrase) for phrase in DIRECTIONAL_PHRASES) + r")\b",
    re.IGNORECASE,
)


def verify_within(
    text: str,
    source: str,
    *,
    source_name: str = "notification body",
    channel: str = "notification",
) -> VerificationResult:
    """Check that `text` introduces no number absent from `source`.

    Reports; never rewrites, exactly as `verify` does. Three ways to fail, and
    they are three different mistakes:

      a number not in `source`   the figure was invented, or re-rounded, or
                                 rescaled -- all of which make the paragraph
                                 disagree with the table above it
      a provenance marker        there was no tool call, so `[t1:...]` points at
                                 nothing and its presence means the model is
                                 answering the wrong prompt
      a directional phrase       the product boundary, on the one channel that
                                 cannot be recalled

    `numbers_annotated` is always zero and `annotation_coverage` is therefore
    meaningless on this path rather than bad. Annotations are forbidden here, so
    the ratio measures compliance with a rule that does not apply.

    `channel` is the same idea applied to the boundary finding rather than the
    figure one, and the two are separate parameters because they are different nouns
    in different sentences -- see `directional_findings`.

    `source_name` names the document in the finding, and it exists because that
    finding does not stop here. `describe_failures` joins it verbatim into the one
    correction message `run_turn` sends, so a caller grounding against a report's
    figures table would be told to go and look at a "notification body" that was
    never in the conversation. The default is Unit 28's noun, so the alert path's
    bytes do not move.
    """
    clean, annotations = split_annotations(text)
    numbers = extract_numbers(clean)

    # Sign dropped, scale kept. A body reading "-5.02%" makes "fell 5.02%" true,
    # because the direction is in the verb -- the same reasoning `renderings`
    # gives. Nothing else is admitted: Decimal equality means "5.0" and "5" both
    # fail against 5.02, and they should, because neither is what the reader is
    # looking at.
    allowed = {abs(number.value) for number in extract_numbers(source)}

    findings: list[Finding] = [
        Finding("L1", "fail", number.raw, f"this figure is not in the {source_name}")
        for number in numbers
        if abs(number.value) not in allowed
    ]
    if annotations:
        findings.append(
            Finding(
                "L1",
                "fail",
                annotations[0].payload,
                "a provenance marker has nothing to point at: no tool was called",
            )
        )
    findings.extend(directional_findings(clean, channel=channel))

    return VerificationResult(
        findings=tuple(findings),
        numbers_checked=len(numbers),
        numbers_annotated=0,
    )


def directional_findings(text: str, *, channel: str = "notification") -> list[Finding]:
    """Every phrasing in `text` that would make it an instruction.

    Separate from `verify_within` so the boundary can be checked on its own, by
    a test and by any future caller on a different channel. One finding per
    distinct phrase rather than per occurrence: three uses of "recommend" is one
    mistake, and repeating it in the audit row would suggest three.

    `channel` names what the text is, and it is a **separate** parameter from
    `verify_within`'s `source_name` rather than the same one reused, because the two
    nouns are different parts of a sentence: one is the document a figure should
    have come from ("not in the figures table"), the other is the thing being
    written ("a report states no direction"). Sharing them produced "a figures table
    states no direction". The default is the noun Unit 28 shipped, so the alert
    path's audit rows and its one correction message do not move.
    """
    hits = dict.fromkeys(match.group(0).lower() for match in _DIRECTIONAL_RE.finditer(text))
    return [
        Finding(
            "BOUNDARY",
            "fail",
            phrase,
            f"a {channel} states no direction, no recommendation and no forecast",
        )
        for phrase in hits
    ]
