# 1. Unit- and sign-aware tolerance in numeric_verify

## Status

Accepted, 2026-12-01. Supersedes the unconditional tolerance introduced in `ac3840a`.

## Context

`numeric_verify` withholds a chat answer, and the alert and report narratives, when a
figure in the prose has no source in the tool results. To decide whether a figure
matches, `renderings` multiplied every tool value by five factors and admitted it with
and without its sign, whatever the text's unit:

| Factor | Introduced | Stated reason | What it actually served |
|---|---|---|---|
| x1 | `ac3840a` | the value as given | every match |
| x100 | `ac3840a` | "a ratio written as a percentage" | 0.032 written as 3.2%, including `[calc:div(...)]` and `[t:ref]` results written as percentages. Removing it fails 3 unit tests |
| x0.01 | `ac3840a` | none | nothing found. Every `*_pct` field a service returns (`unrealized_pct`, `threshold_pct`) is a ratio, so no field needs dividing by 100. Removing it fails 0 of 1,967 unit tests |
| x1e-4, x1e-8 | `ac3840a` | "the myriad scales are the Chinese equivalent" | redundant. `_apply_unit` has folded wan (1e4) and yi (1e8) into the extracted value since the same commit, so "5.23 wan" is compared as 52300 at x1. The factors only admitted the same figure *without* its marker. Removing either fails 0 tests |
| sign dropped | `ac3840a` | "AAPL fell 3.2%" carries the direction in the verb | correct for a matching verb, but also admitted "rose 3.2%" and a bare "3.2%" for -0.032 |

`3232f83` measured the cost in the eval harness ("renderings admits x100 and both
signs, because a model writing 3.2% for a stored 0.032 is right") and compensated
there, with exact Decimal `values` assertions, leaving the verifier unchanged. The
claims audit (`docs/claims_audit.md` 4.4, untracked) then showed the production
consequence: "$1.87" verified against a price of 187.32, and "rose 3.2%" against
-0.032.

The labelled corpus (`evals/verifier_corpus/`, report in `evals/reports/`) measured
the baseline: 0/15 scale errors and 0/12 sign errors caught, 0/42 false positives.

## Decision

1. **A scale factor other than 1 needs a unit marker on the text.** `SCALES_BY_UNIT`:
   a bare number, a currency amount and a wan/yi figure (already folded) compare at x1
   only; a percentage compares at x1 (the tool value is already a percentage, as
   `pct` returns) and x100 (a ratio). x0.01, x1e-4 and x1e-8 are removed.
2. **The sign is kept, and the prose must state a negative.** `renderings` no longer
   admits the negated value. `sign_finding` then reads the direction word nearest the
   number in its clause:
   - a negative value needs a minus on the number or a negative direction word, else
     `SIGN_UNSTATED`;
   - a positive value may be unsigned; a negative direction word, or a minus on the
     number, is `SIGN_CONTRADICTED`;
   - a direction word whose polarity contradicts the value is `SIGN_CONTRADICTED`.
   Nouns that hold both directions -- "profit and loss", zhangdie(fu), yingkui -- are
   blanked before matching, so they state neither.
3. **The repair message says what to write**, e.g. "state the direction: 'fell 3.2%'
   or '-3.2%'", because the turn gets one correction attempt.
4. The same sign rule applies to `verify_within` (alert and report narratives), which
   had the same unconditional `abs()`.
5. Three extractor fixes the stricter rule exposed:
   - a minus before a currency mark is a sign ("-$120.50" is -120.50);
   - a minus after an ASCII letter or digit is a hyphen ("3-5 names" is 3 and 5);
   - in an answer, digits continuing an ASCII word are an identifier ("SYM00",
     "Q3"). The old x1e-8 factor had been grounding the "00" of "SYM00" against any
     value that rounds to 0. The unmasked reading a summary uses keeps every digit.

The typed alternative -- unit metadata on every tool field, so x100 is admitted only
for a field declared a ratio -- was not taken now: it touches every tool schema and
`TOOLSET_VERSION`. It is the revisit condition below.

## Consequences

Measured on the same corpus after the change: 15/15 scale and 12/12 sign errors
caught, 0/42 false positives. The before/after table is
[verifier_corpus.md](../../evals/reports/verifier_corpus.md). The CI eval job and
`scripts/check_all.py` run `scripts/eval_verifier_corpus.py --check` against the
committed after-report, and fail when any class catches less or flags more.

Positive:

- Off-by-100, off-by-1e4 and off-by-1e8 figures without a justifying unit fail L1.
- A flipped or unstated sign fails, with a code a caller can branch on and a repair
  message that names the fix.
- The eval harness's x100 world is now rejected by the verifier itself, not only by
  the golden `values` assertion.

Negative:

- More answers are withheld. A correct unsigned magnitude for a negative value with a
  neutral verb ("AAPL changed 3.2%") is refused where it used to pass. That is the
  intent, but it spends the repair turn, and an optional narrative that misses it
  falls back to the plain template.
- The direction lexicon is a fixed word list. A negative written with a verb it lacks
  is refused as unstated; "up" in "makes up" or "down" in "broken down by" is read as
  a direction. Both fail closed or are harmless only while the sign agrees.
- "Nearest word in the clause" can pick the wrong word in a clause with two directions
  and no punctuation ("AAPL fell while MSFT rose 5%").
- A percent marker still admits x100 on any field, so a price written as a percentage
  of itself passes. Only typed unit metadata closes that.
- Digits inside identifiers ("Q3", "H1") are no longer checked in an answer: a missed
  check, never a blocked answer.

Still not caught, and out of scope here:

- **Entity binding.** An unannotated figure attributed to the wrong instrument only
  warns, and one attributed to an instrument no result names passes (3/4 corpus
  `entity_binding` items still pass).
- **Attribution and causation.** "fell 3.2% because of earnings" -- the number is
  checked, the "because" is not.
- **Paraphrase.** A number written in a form the extractor does not parse (Chinese
  numerals with a percent prefix, "yi wan er qian") is not checked at all.
- **A right magnitude in the wrong place.** A whitelisted value grounds anywhere in
  the answer.

## Revisit when

Tool schemas carry typed unit metadata (ratio, percent, amount, count, identifier) on
every numeric field. Then x100 can be admitted only for a ratio field, and the sign
rule can tell a signed change from an unsigned level.
