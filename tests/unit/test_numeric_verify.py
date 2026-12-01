"""numeric_verify: L1-L3 against a transcript.

The annotated model text in here is hand-authored, and unlike the provider
fixtures that is legitimate rather than a compromise. A captured fixture is
required when the format belongs to someone else -- the whole point of the
Finnhub recording is that we cannot know what their frames look like by
believing hard enough. The `[t1:path]` / `[calc:...]` grammar is defined by
this project, in this repository, so a hand-written example is the definition
and not a guess about it. Nothing here waits on a model, and Unit 6a's replay
regime exists precisely so that it does not have to.

The transcript below is the real shape of `services/market.get_quotes`, not an
invented one, so a change to that DTO shows up here as a failing test rather
than as a verifier quietly checking against a document nobody returns.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.domain.numeric_verify import (
    CALC_OPERATORS,
    CalcError,
    RefError,
    ToolReceipt,
    entity_of,
    evaluate_calc,
    extract_numbers,
    harvest,
    mask_non_financial,
    renderings,
    resolve_ref,
    split_annotations,
    verify,
)

# Chinese fragments, escaped because scripts/check_ascii_source.py scans tests/
# as well as app/. Romanised names and a gloss so the table stays readable.
SAN_CHENG = "\u4e09\u6210"  # san cheng: three tenths, i.e. 30%
LIANG_GE_BAI_FEN_DIAN = "\u4e24\u4e2a\u767e\u5206\u70b9"  # two percentage points
SHI_WAN = "10\u4e07"  # 10 wan: 100,000
SHI_ER_WAN = "12\u4e07"  # 12 wan: 120,000
XIA_DIE = "\u4e0b\u8dcc"  # xiadie: "fell"
ZHAN_ZU_HE = "\u5360\u7ec4\u5408"  # zhan zuhe: "of the portfolio"
GUO_QU_SAN_GE_YUE = "\u8fc7\u53bb3\u4e2a\u6708"  # the past 3 months
QIAN_WU_DA = "\u524d5\u5927"  # the top 5
ZONG_ZHI = "\u603b\u503c"  # zongzhi: "total value"
DATE_2026 = "2026\u5e748\u670814\u65e5"  # 2026-08-14 written in Chinese
# The two characters a model may write where arithmetic means "minus".
TRUE_MINUS = "\u2212"  # U+2212, which DeepSeek writes and Gemini does not
FULL_WIDTH_MINUS = "\uff0d"


QUOTES = ToolReceipt(
    seq=1,
    name="get_quote",
    result={
        "as_of": "2026-08-14T15:39:00+00:00",
        "data_quality": {"coverage": "2/3", "stale": [], "unresolved": ["TSLA"]},
        "quotes": [
            {
                "symbol": "AAPL",
                "exchange": "NASDAQ",
                "currency": "USD",
                "price": "305.86",
                "as_of": "2026-08-14T15:39:00+00:00",
                "stale": False,
                "change_pct": "-0.0324",
                "market_value": "30000.00",
            },
            {
                "symbol": "MSFT",
                "exchange": "NASDAQ",
                "currency": "USD",
                "price": "410.20",
                "as_of": "2026-08-14T15:38:00+00:00",
                "stale": True,
                "change_pct": "-0.011",
                "market_value": "70000.00",
            },
        ],
        "total_value": "100000.00",
    },
)
TRANSCRIPT = [QUOTES]


# -- harvesting the whitelist ---------------------------------------------------


def test_a_boolean_is_not_a_number():
    """`isinstance(True, int)` is true in Python, and letting that through puts
    1 in the whitelist for every flag in every tool result. One is a number
    narratives say constantly, so this single conflation would ground a large
    class of invented claims."""
    receipt = ToolReceipt(1, "t", {"stale": True, "fresh": False})
    assert harvest([receipt]) == {}


def test_a_timestamp_is_not_a_quantity():
    """Harvesting `as_of` would put the year, month and day into the whitelist,
    so a hallucinated 2026 would verify against the clock."""
    values = harvest([ToolReceipt(1, "t", {"as_of": "2026-08-14T15:39:00+00:00"})])
    assert values == {}


def test_a_bare_clock_time_is_not_a_quantity():
    assert harvest([ToolReceipt(1, "t", {"at": "09:30"})]) == {}


def test_coverage_contributes_both_of_its_parts_and_not_their_quotient():
    """"three of the five you asked about" is the fact. 0.6 is a number nobody
    wrote and would ground a claim nobody made."""
    values = harvest([ToolReceipt(1, "t", {"data_quality": {"coverage": "2/3"}})])
    assert set(values) == {Decimal(2), Decimal(3)}
    assert Decimal("0.6") not in values


def test_a_float_is_read_through_repr():
    """The invariant is Decimal(repr(x)), never Decimal(x). A tool result can
    still carry a float after a JSON round trip even though the float zone is
    risk_model only."""
    values = harvest([ToolReceipt(1, "t", {"score": 0.1})])
    assert Decimal("0.1") in values


def test_a_harvested_path_is_written_in_the_annotation_grammar():
    """One path grammar, not two. A harvested path is fed straight to
    `entity_of`, which parses the `t1:path` form the model writes -- so a
    harvest that used a dot instead of a colon would resolve nothing, and the
    proximity heuristic would silently never fire. A check that produces no
    findings is indistinguishable from a check that found nothing wrong."""
    values = harvest(TRANSCRIPT)
    assert "t1:quotes.0.price" in values[Decimal("305.86")]
    assert entity_of("t1:quotes.0.price", TRANSCRIPT) == "AAPL"


# -- reading numbers out of prose ----------------------------------------------


def test_a_thousands_separator_and_a_currency_mark_are_read():
    numbers = extract_numbers("Total value is $100,000.")
    assert [n.value for n in numbers] == [Decimal(100000)]
    assert numbers[0].unit == "currency"


def test_a_true_minus_sign_is_read_as_a_minus():
    """Found by running a second provider: DeepSeek writes U+2212 where Gemini
    writes an ASCII hyphen, and a sign class of `[-+]` read its negative amounts as
    positive."""
    assert extract_numbers(f"a loss of {TRUE_MINUS}2,014.50 today")[0].value == Decimal("-2014.50")
    assert extract_numbers(f"down {FULL_WIDTH_MINUS}3.43%")[0].value == Decimal("-3.43")


def test_an_unsigned_number_is_not_quietly_negated():
    """The guard for a bug that 706 tests could not see.

    `sign` is an optional group, so it is `""` for every unsigned number, and the
    first version of this tested `"" in _MINUS_SIGNS` -- a substring test, True for
    the empty string. Every positive figure in every answer came back negative and
    nothing failed, because `renderings` then treated a sign carried by the verb as
    the same claim. So this asserts the boring half, which is the half that broke.
    """
    assert extract_numbers("a price of 305.86")[0].value == Decimal("305.86")
    assert extract_numbers("up 3.43%")[0].value == Decimal("3.43")
    # A dash joining two numbers is a range, not a sign: since sign is checked, a
    # "-5" read out of "3-5 names" would need a negative value to ground against.
    assert [n.value for n in extract_numbers(f"3{TRUE_MINUS}5 names")] == [
        Decimal("3"),
        Decimal("5"),
    ]


def test_a_minus_is_a_sign_wherever_it_leads_the_figure():
    assert extract_numbers("a change of -5")[0].value == Decimal("-5")
    assert extract_numbers(f"a change of {TRUE_MINUS}5")[0].value == Decimal("-5")
    assert extract_numbers("P&L is -$120.50")[0].value == Decimal("-120.50")
    assert extract_numbers("P&L is $-120.50")[0].value == Decimal("-120.50")
    # CJK characters are not word characters, so a minus after one stays a sign.
    assert extract_numbers("\u6da8\u8dcc\u5e45\u4e3a-2.1%")[0].value == Decimal("-2.1")


def test_digits_inside_an_identifier_are_not_a_figure_in_an_answer():
    assert extract_numbers("SYM00 is at 61250.10")[0].value == Decimal("61250.10")
    assert [n.value for n in extract_numbers("the Q3 review")] == []
    # The unmasked reading a summary uses keeps every digit.
    assert [n.value for n in extract_numbers("the Q3 review", mask=False)] == [Decimal("3")]


def test_a_percentage_keeps_the_precision_the_text_committed_to():
    assert extract_numbers("down 3.2%")[0].places == 1
    assert extract_numbers("down 3.20%")[0].places == 2


def test_a_myriad_scale_multiplies_the_value_and_lowers_the_precision():
    """"10 wan" is 100,000, and one decimal place at that scale is a claim to
    the nearest thousand rather than the nearest tenth. Reading the digits
    without the scale is an error of four orders of magnitude; reading the scale
    without adjusting the precision rejects correct sentences."""
    (number,) = extract_numbers(SHI_WAN)
    assert number.value == Decimal(100000)

    (rounded,) = extract_numbers("10.5\u4e07")
    assert rounded.value == Decimal(105000)
    assert rounded.places == -3


def test_a_chinese_tenth_is_read_as_a_percentage():
    (number,) = extract_numbers(SAN_CHENG)
    assert number.value == Decimal(30)
    assert number.unit == "percent"


def test_a_chinese_percentage_point_is_read():
    (number,) = extract_numbers(LIANG_GE_BAI_FEN_DIAN)
    assert number.value == Decimal(2)
    assert number.unit == "percent"


@pytest.mark.parametrize(
    "text",
    [
        GUO_QU_SAN_GE_YUE,
        QIAN_WU_DA,
        DATE_2026,
        "2026-08-14",
        "over the past 3 months",
        "your top 5 holdings",
        "in the last 30 days",
        "09:30",
        # An English date by month name, which no pattern reached: the ISO
        # pattern needs the hyphens and the bare-year pattern only ever took the
        # year, so the *day* was extracted as a quantity and checked. Every
        # spelling, because a model picks whichever one it likes.
        "through Aug 18, 2026",
        "through August 18, 2026",
        "as of 18 Aug 2026",
        "as of 18 August 2026",
        "on Sept 1",
        "on Dec. 31, 2025",
        # And the same date at the end of a sentence, which is the shape that
        # actually withheld an answer: the year's trailing guard excluded a
        # following ".", so a year ending a sentence was never masked at all.
        "The window ends Aug 18, 2026.",
        "The window ends 2026-08-18.",
        "Rebalanced in 2026, then held.",
        # A hyphenated duration, which is how the horizon of a risk figure is
        # written. `\\s*` matches nothing, so "1 day" and "1day" were both already
        # masked and only the hyphen spelling leaked -- and it is the spelling
        # "1-day 95% value-at-risk" uses, so the 1 was checked as a claim.
        "the 1-day horizon",
        "a 10-day window",
        "over a 250-day window",
        "the 3-month return",
        "a 5-year history",
        # An en dash, a different codepoint that reads the same in prose.
        "the 1\u2013day horizon",
    ],
)
def test_a_date_a_duration_or_a_rank_is_not_a_quantity(text: str):
    """The false-positive side, which is the expensive one. A verifier that
    flags the 3 in "the past 3 months" gets switched off, and a switched-off
    verifier checks nothing."""
    assert extract_numbers(text) == []


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # `Dec`, and this is the one that would actually be met: the mask replaces
        # "Decreased 3" and leaves ".2%" behind, so the claim becomes 0.2.
        ("Decreased 3.2% since then", Decimal("3.2")),
        ("Maybe 12 holdings", Decimal(12)),  # May, which has no long form
        ("Marked 5 rows", Decimal(5)),  # Mar
        ("Separate 8 accounts", Decimal(8)),  # Sep
    ],
)
def test_a_word_beginning_with_a_month_abbreviation_is_not_a_date(text: str, value: Decimal):
    """The word boundary after the month name, which mutation testing found untested.

    `Mar(?:ch)?` without a following `\\b` matches the "Mar" inside "Market", so the
    date pattern would reach across an ordinary English word and take the number
    after it. Finance prose is full of these -- "Decreased", "Maybe", "Marked",
    "Separate" -- and the comment in `_NON_FINANCIAL` asserted the boundary was
    load-bearing while nothing checked that it was.
    """
    (number,) = extract_numbers(mask_non_financial(text))
    assert number.value == value


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("1900.01", Decimal("1900.01")),
        ("2026.50", Decimal("2026.50")),
        ("$2,026.00", Decimal("2026.00")),
    ],
)
def test_a_price_that_looks_like_a_year_is_still_a_price(text: str, value: Decimal):
    """The other side of the year mask, and the reason its guards cannot simply go.

    Without them `\\b` treats a decimal point as a boundary, so "1900.01" had its
    leading four digits masked as a year and the verifier checked the remaining
    "01" against the transcript -- every price between 1900 and 2099 affected, found
    by a property test. Widening the mask to reach a year at a sentence end must not
    reintroduce that: what separates the two is whether a **digit** follows the
    separator, never the separator itself.
    """
    (number,) = extract_numbers(mask_non_financial(text))
    assert number.value == value


def test_masking_preserves_length_so_offsets_survive():
    """Annotations are bound to numbers by offset, so a mask that changed the
    length would attach a marker to the wrong number -- and then verify a
    correct claim against someone else's value."""
    text = "over the past 3 months AAPL rose"
    assert len(mask_non_financial(text)) == len(text)


# -- annotations ----------------------------------------------------------------


def test_the_digits_inside_an_annotation_are_not_claims():
    """`[t1:quotes.0.change_pct]` contains a 1 and a 0. Extracting before
    stripping would take the tool-call index for a number the sentence asserts
    and then check it against the transcript."""
    clean, annotations = split_annotations("AAPL fell 3.2%[t1:quotes.0.change_pct].")
    assert clean == "AAPL fell 3.2%."
    assert [a.kind for a in annotations] == ["ref"]
    assert [n.value for n in extract_numbers(clean)] == [Decimal("3.2")]


def test_an_annotation_is_bound_to_the_number_it_follows():
    text = "AAPL 305.86[t1:quotes.0.price] and MSFT 410.20[t1:quotes.1.price]"
    clean, annotations = split_annotations(text)
    numbers = extract_numbers(clean)
    assert [a.payload for a in annotations] == [
        "t1:quotes.0.price",
        "t1:quotes.1.price",
    ]
    # Each marker sits immediately after its own number.
    assert annotations[0].offset == numbers[0].end
    assert annotations[1].offset == numbers[1].end


# -- tolerance ------------------------------------------------------------------


def test_a_ratio_may_be_written_as_a_percentage():
    assert Decimal("-3.2") in renderings(Decimal("-0.0324"), 1, "percent")


def test_only_a_percent_marker_justifies_x100():
    assert Decimal("-3.2") not in renderings(Decimal("-0.0324"), 1)
    assert Decimal("-3.2") not in renderings(Decimal("-0.0324"), 1, "currency")


def test_no_unit_justifies_a_hundredth_or_the_myriad_factors():
    value = Decimal("187.32")
    for unit in ("none", "currency", "scale", "percent"):
        assert Decimal("1.87") not in renderings(value, 2, unit)
        assert Decimal("0.0187") not in renderings(value, 4, unit)
        assert Decimal("0.00000187") not in renderings(value, 8, unit)


def test_the_sign_is_kept_and_the_verb_is_checked_instead():
    """"AAPL fell 3.2%" writes a positive number for a negative change: `renderings`
    no longer admits it, `sign_finding` reads the verb."""
    assert Decimal("3.2") not in renderings(Decimal("-0.0324"), 1, "percent")
    assert verify("AAPL fell 3.2% today.", TRANSCRIPT).passed


def test_precision_beyond_what_the_value_supports_is_not_a_rendering():
    assert Decimal("-3.25") not in renderings(Decimal("-0.0324"), 2, "percent")


# -- L1 -------------------------------------------------------------------------


def test_a_quoted_price_passes():
    assert verify("AAPL is at 305.86.", TRANSCRIPT).passed


def test_a_fabricated_number_fails():
    result = verify("AAPL fell 8.7% today.", TRANSCRIPT)
    assert not result.passed
    assert result.failures[0].layer == "L1"


def test_precision_tampering_fails():
    """3.24 rounds to 3.2, and the model wrote 3.25. Both look right at a
    glance, which is exactly why a machine checks it."""
    assert not verify("AAPL fell 3.25% today.", TRANSCRIPT).passed
    assert verify("AAPL fell 3.2% today.", TRANSCRIPT).passed


def test_answering_with_a_number_and_no_tool_call_fails_and_says_so():
    result = verify("Your portfolio is worth $47,000.", [])
    assert not result.passed
    assert "no tool was called" in result.failures[0].detail


def test_a_chinese_claim_is_checked_like_any_other():
    """A whitelist that cannot read the sentences users see is not checking
    them. Thirty percent is not in the transcript; AAPL is 30% of the
    portfolio by market value, but nothing returned that as a value."""
    assert not verify(f"AAPL {XIA_DIE} {SAN_CHENG}", TRANSCRIPT).passed


def test_a_correct_chinese_amount_passes():
    assert verify(SHI_WAN, TRANSCRIPT).passed
    assert not verify(SHI_ER_WAN, TRANSCRIPT).passed


# -- L2 -------------------------------------------------------------------------


def test_a_derivation_is_recomputed_rather_than_trusted():
    text = f"AAPL {ZHAN_ZU_HE} 30%[calc:div(t1:quotes.0.market_value, t1:total_value)]"
    assert verify(text, TRANSCRIPT).passed


def test_a_wrong_derivation_fails_and_reports_the_right_answer():
    text = "AAPL is 25%[calc:div(t1:quotes.0.market_value, t1:total_value)] of the portfolio"
    result = verify(text, TRANSCRIPT)
    assert not result.passed
    assert result.failures[0].layer == "L2"
    assert "0.3" in result.failures[0].detail


def test_the_operators_are_a_fixed_allowlist():
    assert CALC_OPERATORS == {"div", "sub", "add", "mul", "pct", "sum", "max", "min"}


def test_an_unknown_operator_is_refused_rather_than_evaluated():
    with pytest.raises(CalcError, match="unknown calc operator"):
        evaluate_calc("pow(2, 10)", TRANSCRIPT)


def test_there_is_no_general_expression_evaluator():
    """The sandbox risk Block 04 rules out. Anything that is not an allowlisted
    call over numbers and tool references is refused, not executed."""
    for hostile in ("__import__('os')", "1+1", "div(t1:total_value, 0) if True else 0"):
        with pytest.raises((CalcError, RefError)):
            evaluate_calc(hostile, TRANSCRIPT)


def test_calls_may_nest_because_the_allowlist_still_bounds_them():
    assert evaluate_calc("div(sum(1, 2, 3), mul(2, 3))", TRANSCRIPT) == Decimal(1)


def test_dividing_by_zero_is_reported_and_never_rendered_as_zero():
    """A share of nothing is not zero. It is a sentence that should not have
    been written, and it is the caller who is told so."""
    with pytest.raises(CalcError, match="by zero"):
        evaluate_calc("div(t1:quotes.0.market_value, 0)", TRANSCRIPT)


def test_arity_is_checked():
    with pytest.raises(CalcError, match="exactly 2"):
        evaluate_calc("div(1, 2, 3)", TRANSCRIPT)


def test_pct_is_a_quotient_in_percentage_terms():
    assert evaluate_calc("pct(t1:quotes.0.market_value, t1:total_value)", TRANSCRIPT) == Decimal(30)


# -- references -----------------------------------------------------------------


def test_a_reference_to_a_tool_call_that_did_not_happen_fails():
    result = verify("AAPL is at 305.86[t9:quotes.0.price].", TRANSCRIPT)
    assert not result.passed
    assert "did not happen" in result.failures[0].detail


def test_a_reference_to_a_missing_path_fails():
    with pytest.raises(RefError, match="no such path"):
        resolve_ref("t1:quotes.0.nonexistent", TRANSCRIPT)


def test_a_reference_whose_value_disagrees_with_the_text_fails():
    result = verify("AAPL is at 999.99[t1:quotes.0.price].", TRANSCRIPT)
    assert not result.passed
    assert result.failures[0].layer == "L1"


# -- L3 -------------------------------------------------------------------------


def test_the_owner_of_a_value_is_found_by_walking_up_the_path():
    assert entity_of("t1:quotes.0.change_pct", TRANSCRIPT) == "AAPL"
    assert entity_of("t1:quotes.1.price", TRANSCRIPT) == "MSFT"


def test_an_annotated_attribution_error_fails():
    """The hallucination class the whitelist alone cannot see: both numbers are
    real, and the model has attached one to the wrong company. With an
    annotation present this is not a guess."""
    result = verify("MSFT fell 3.2%[t1:quotes.0.change_pct] today.", TRANSCRIPT)
    assert not result.passed
    assert result.failures[0].layer == "L3"
    assert "AAPL" in result.failures[0].detail


def test_a_correct_attribution_passes():
    assert verify("AAPL fell 3.2%[t1:quotes.0.change_pct] today.", TRANSCRIPT).passed


def test_a_currency_code_beside_a_price_is_not_an_attribution_error():
    """The first real chat turn failed exactly here, and the answer was correct.

    A quote result carries `currency: "USD"` and `exchange: "NASDAQ"`, and while
    every capitalized leaf counted as an entity, writing the currency after the
    amount -- which is how money is written -- put a name beside the number that
    `entity_of` can never return. So the owner could not match it, and the check
    blocked. Both halves of L3 now read `_ENTITY_FIELDS`.
    """
    result = verify(
        "The current price is 305.86 USD[t1:quotes.0.price] on NASDAQ.", TRANSCRIPT
    )

    assert result.passed, [f.detail for f in result.failures]


def test_two_markers_stacked_at_one_offset_are_not_two_claims_about_one_number():
    """A correct answer this withheld, found by pointing DeepSeek at the risk question.

    The prompt asks for the marker "immediately after" its number, and a model that
    cites two figures in one clause instead stacks both refs at the end -- which is
    how a person writes a citation. `split_annotations` records an offset into the
    cleaned text, so two adjacent markers get the **identical** offset, and `_attach`
    hands both to the nearest preceding number with nothing marking that number as
    already claimed. The first ref then "disagrees" with a figure it was never about.

    `_bind` already drops a ref that is not a claim about a number; two refs that
    resolve to *different* values cannot both be claims about **one** number, so at
    most one of them is about it and the grammar cannot say which. That is ambiguous
    provenance rather than a fabricated citation, so the number reverts to the
    whitelist -- which still checks it, per this module's own rule that dropping a
    citation can only move a number to a different check and never past one.
    """
    text = "About $30,000 of the $100,000 total[t1:quotes.0.market_value][t1:total_value]."

    result = verify(text, TRANSCRIPT)

    assert result.passed, [f.detail for f in result.failures]


def test_stacked_markers_do_not_excuse_a_number_that_is_in_no_result():
    """The other direction, so the fix above cannot become a way to be excused.

    Dropping the ambiguous refs must leave the number on the whitelist path, not
    past every check. 55,555 is in no tool result, so it still fails.
    """
    text = "About $55,555 of the $100,000 total[t1:quotes.0.market_value][t1:total_value]."

    result = verify(text, TRANSCRIPT)

    # Exactly one failure, and it is the invented figure. Two would mean the
    # stacked refs are still being checked against the total beside it.
    assert [f.claim for f in result.failures] == ["$55,555"], [
        f"{f.claim}: {f.detail}" for f in result.failures
    ]


def test_a_stacked_ref_that_does_not_resolve_is_still_kept_and_still_fails():
    """A fabricated citation must never be excused by sitting beside another one.

    `_bind`'s recorded rule is that a ref which does not resolve is kept and fails,
    because "it did not resolve" cannot be a way out. Collision handling is about
    refs that resolve to different values, so an unresolvable one is exempt from it.
    """
    text = "About $30,000 of the $100,000 total[t1:quotes.0.market_value][t1:no.such.path]."

    result = verify(text, TRANSCRIPT)

    assert not result.passed


def test_an_unresolvable_ref_is_not_excused_by_an_ambiguous_group_around_it():
    """The dangerous half, and mutation testing is what found this test missing.

    The group here is genuinely ambiguous -- two refs resolving to 30,000 and to
    100,000 -- *and* it carries a citation that resolves to nothing. Skipping the
    unresolvable one while judging ambiguity would make the group ambiguous, drop
    every ref in it including the fabricated one, and send the number to a whitelist
    that happily finds it. A fabricated citation would be excused by standing next to
    a disagreement, which is the one thing this layer must never allow.

    So an unresolvable ref does not merely survive the filter: its presence stops the
    filter applying to the group at all.
    """
    text = (
        "About $30,000 of the $100,000 total"
        "[t1:quotes.0.market_value][t1:total_value][t1:no.such.path]."
    )

    result = verify(text, TRANSCRIPT)

    assert not result.passed
    assert any("no.such.path" in f.detail for f in result.failures), [
        f.detail for f in result.failures
    ]


def test_two_stacked_refs_that_agree_are_both_kept():
    """Refs that agree are not ambiguous, so the number keeps its provenance.

    Two tools reporting one figure is a real shape and there is nothing to
    disambiguate: both refs are claims about the same value, so both stand. Asserted
    on `numbers_annotated` rather than on `passed`, because dropping a citation sends
    the number to the whitelist where it also passes -- the verdict cannot tell the
    two apart, and annotation coverage is what the run records.
    """
    second = ToolReceipt(seq=2, name="get_positions", result={"total_value": "100000.00"})
    text = "The total is $100,000[t1:total_value][t2:total_value]."

    result = verify(text, [QUOTES, second])

    assert result.passed, [f.detail for f in result.failures]
    assert result.numbers_annotated == 1


def test_the_next_records_heading_is_not_what_this_number_is_about():
    """A correct answer this withheld, before the window was clipped to one line.

    Found by pointing a second provider at the portfolio question: DeepSeek answers
    in a structured list where Gemini answered in prose, so the last figure of one
    record sits a few characters before the next record's heading. Every citation in
    the real answer was right. "AAPL" was two hundred characters back and outside the
    window, "MSFT" was inside it, and L3 blocked the run.
    """
    text = (
        "**AAPL**\n"
        "- Market value: $30,000[t1:quotes.0.market_value]\n"
        "- Weight: -3.2%[t1:quotes.0.change_pct]\n"
        "\n"
        "**MSFT**\n"
        "- Market value: $70,000[t1:quotes.1.market_value]\n"
    )

    result = verify(text, TRANSCRIPT)

    assert result.passed, [f.detail for f in result.failures]


def test_an_attribution_error_inside_one_line_still_fails():
    """The other direction, so clipping the window cannot quietly switch L3 off.

    Same transcript, same citation, and the wrong name on the *same line* as the
    number -- which is where a real misattribution lives.
    """
    result = verify("- MSFT weight: -3.2%[t1:quotes.0.change_pct]\n", TRANSCRIPT)

    assert not result.passed
    assert result.failures[0].layer == "L3"
    assert "AAPL" in result.failures[0].detail


def test_clipping_the_window_can_add_a_warning_and_never_a_block():
    """The honest cost of the line clipping, pinned so it reads as known.

    `_proximity_warning` wants exactly one nearby name and returns early on two, so
    narrowing a two-entity window down to one *enables* a branch that used to be
    skipped. Here 305.86 is AAPL's price, written with no annotation on a line whose
    only entity name is MSFT, with "AAPL" on the line above and within 24 characters
    of it -- so before clipping the heuristic saw two names and said nothing.

    The warning it now emits is the right one: a value belonging to one record with
    another record's name beside it is exactly what that heuristic is for. What must
    stay true is the second half -- this direction can only ever produce `warn`.
    """
    text = "AAPL\n305.86 was the level, MSFT aside.\n"

    result = verify(text, TRANSCRIPT)

    assert result.passed, "a suspicion must never block"
    assert any(f.severity == "warn" and f.layer == "L3" for f in result.findings)
    assert not any(f.severity == "fail" for f in result.findings)


def test_an_est_on_money_is_refused_even_when_the_money_word_is_a_line_above():
    """`_reads_as_money` deliberately does not take the line clipping.

    That window decides whether to refuse an `[est]`, so narrowing it would remove
    refusals -- the opposite direction from the entity window, where narrowing
    removes findings. This is the case that would have been let through.
    """
    result = verify("Portfolio value:\n47000[est]\n", TRANSCRIPT)

    assert not result.passed
    assert "not permitted" in result.failures[0].detail


def test_an_unannotated_attribution_error_warns_and_does_not_block():
    """The compensating heuristic. It must never reach the blocking path: a
    coordinate clause puts two companies within a few characters of both
    numbers, and a false positive there gets the whole feature switched off."""
    result = verify("MSFT fell 3.2% today.", TRANSCRIPT)
    assert result.passed, "a suspicion must not block"
    assert any(f.severity == "warn" and f.layer == "L3" for f in result.findings)


# -- which number a marker is about ---------------------------------------------
#
# Every verification failure in real traffic was one shape: a marker written for
# something that is not a quantity, walking backwards and stealing the last
# number it found. Measured over 39 recorded answers and 79 markers -- 58 flush
# against their number, 17 one space away, and 4 separated by a word. All 4 of
# the last group were this defect, and all 3 distinct answers they came from were
# correct answers that got withheld.


def test_a_marker_on_a_currency_code_does_not_steal_the_price():
    """Recorded, verbatim: run 939, a correct answer withheld.

    The model cited where "USD" came from. That is the right instinct and the
    grammar has no way to express it, so the marker bound to 61340 -- which
    already carried its own correct citation -- and `quotes.0.currency` is not a
    number, so the answer failed.
    """
    result = verify(
        "The current price is 305.86[t1:quotes.0.price] USD[t1:quotes.0.currency].",
        TRANSCRIPT,
    )

    assert result.passed, [f.detail for f in result.failures]


def test_a_marker_on_a_timestamp_does_not_steal_the_price():
    """The same defect through `as_of` rather than `currency`, also recorded."""
    result = verify(
        "AAPL is at 305.86[t1:quotes.0.price] as of "
        "2026-08-14T15:39:00+00:00[t1:quotes.0.as_of].",
        TRANSCRIPT,
    )

    assert result.passed, [f.detail for f in result.failures]


def test_dropping_a_non_numeric_citation_does_not_launder_a_fabricated_number():
    """The adversarial case, and the reason the relaxation is safe.

    Ignoring a citation must not be a way to be excused from checking. A dropped
    marker leaves the number unannotated, which sends it to the whitelist -- so
    the only thing a model gains by citing a currency code is a *stricter* check
    than the one it was trying to satisfy.
    """
    result = verify("The price is 99999.00[t1:quotes.0.currency].", TRANSCRIPT)

    assert not result.passed
    assert result.failures[0].layer == "L1"
    assert "no tool result contains this value" in result.failures[0].detail


def test_a_citation_that_resolves_to_nothing_is_kept_and_fails():
    """A ref that does not resolve is a fabricated citation, not a stray marker.

    The two look similar and must not be treated alike: "points at a string" is
    the model being over-helpful, while "points at a path that does not exist" is
    the invention this layer exists to catch. Only the first is dropped.
    """
    result = verify("The price is 305.86[t1:quotes.0.nonexistent].", TRANSCRIPT)

    assert not result.passed
    assert "no such path" in result.failures[0].detail


def test_a_stray_est_cannot_excuse_a_number_that_is_already_cited():
    """`est` switches comparison off, so a stolen one is the expensive direction.

    The marker on "today" was written for the day, not for the amount, and the
    amount has a citation of its own -- so the `est` is dropped and the ref is
    checked. 47000 is not what `total_value` holds.
    """
    result = verify(
        "The portfolio is worth 47000[t1:total_value] today[est].", TRANSCRIPT
    )

    assert not result.passed
    assert "t1:total_value holds 100000.00" in result.failures[0].detail


def test_a_far_est_still_excuses_a_number_that_nothing_else_vouches_for():
    """The regression the unconditional distance rule caused, and why it is gone.

    "Around 7 holdings" is a correct qualitative sentence and the `est` is the
    only thing standing between the 7 and a whitelist it was never in. Dropping
    the marker because a word sits before it withholds a right answer -- which is
    the exact defect this section removes, reintroduced while closing a hole that
    occurs nowhere in the recorded traffic.

    The transcript here is deliberately its own, not the module-level one: 7 is
    grounded by coincidence against `TRANSCRIPT`, because 70000.00 renders to 7
    under the scale tolerance. That accident is what made the regression
    invisible -- the existing qualitative test uses the adjacent form and passes
    either way, and the far form passed for a reason that had nothing to do with
    the rule.
    """
    receipt = ToolReceipt(
        seq=1, name="get_quote", result={"quotes": [{"symbol": "AAPL", "price": "305.86"}]}
    )

    assert verify("Around 7 holdings[est] look unusual.", [receipt]).passed
    assert not verify("Around 7 holdings look unusual.", [receipt]).passed, (
        "and without the marker the same sentence is still checked"
    )


def test_a_far_est_on_a_bare_amount_is_still_refused():
    """The hole the distance rule was reaching for stays closed from the other
    side: with nothing else vouching for the number the `est` is kept, and `est`
    on a monetary amount is refused whatever its distance."""
    receipt = ToolReceipt(seq=1, name="get_quote", result={"quotes": []})
    result = verify("The portfolio is worth 47000 today[est].", [receipt])

    assert not result.passed
    assert "not permitted" in result.failures[0].detail


def test_punctuation_between_a_number_and_an_est_does_not_separate_them():
    """The distance rule reads words, not characters: a closing bracket or a
    comma is still the same clause, and both shapes occur in real answers."""
    result = verify("It fell about (4%),[est] give or take.", TRANSCRIPT)

    assert not result.passed, "the est still belongs to that number"
    assert "not permitted" in result.failures[0].detail


def test_a_calc_separated_by_a_spelled_out_unit_still_binds():
    """The asymmetry between `est` and `calc`, which is the whole design.

    Dropping an `est` can only tighten the check. Dropping a `calc` sends a
    derived value to the whitelist, where a genuine derivation is not -- 104.34 is
    a difference of two prices and appears nowhere in the transcript under any
    rendering. So the distance rule applies to one marker kind and deliberately
    not to the other.

    The first version of this test used a ratio written as a percentage, and
    mutation testing found it toothless: `renderings` already treats -0.0324 and
    3.24% as the same claim, so dropping that marker changed nothing and the test
    would have passed with the rule applied to `calc` as well. A derived value
    the whitelist cannot reach is the only kind that discriminates.
    """
    result = verify(
        "MSFT trades 104.34 dollars above "
        "AAPL[calc:sub(t1:quotes.1.price,t1:quotes.0.price)].",
        TRANSCRIPT,
    )

    assert result.passed, [f.detail for f in result.failures]


def test_a_misattribution_carrying_only_a_non_numeric_citation_warns():
    """The price of the relaxation, asserted so it reads as a decision.

    305.86 is AAPL's and the sentence says MSFT. With a numeric citation that is
    a blocking L3 -- the model told us which record it meant and named another.
    With the citation pointing at a currency code there is no such statement to
    contradict, so the number falls to the unannotated path and the proximity
    heuristic warns instead. That is the softer answer, and it is the right one
    here: the same guess blocks nothing anywhere else in this module, because a
    coordinate clause makes it wrong often enough.
    """
    result = verify("MSFT is at 305.86[t1:quotes.0.currency] today.", TRANSCRIPT)

    assert result.passed
    assert any(f.severity == "warn" and f.layer == "L3" for f in result.findings)


def test_a_number_whose_only_marker_was_dropped_counts_as_unannotated():
    """Coverage has to report what was actually checked as a citation.

    Otherwise a stray marker inflates the provenance badge: the answer would be
    shown as fully sourced on the strength of a citation the verifier ignored.
    """
    result = verify("The price is 305.86[t1:quotes.0.currency].", TRANSCRIPT)

    assert result.passed, "305.86 is in the transcript"
    assert result.numbers_checked == 1
    assert result.numbers_annotated == 0


def test_a_microsecond_timestamp_carries_no_quantity():
    """Recorded: `.128000+00:00` was left unmasked, so a model quoting the
    timestamp it had just been given had 128000 read out of it as a claim and
    reported as fabricated. Every `as_of` this project emits has that tail."""
    masked = mask_non_financial("as of 2026-08-17T17:02:25.128000+00:00 the price held")

    assert "128000" not in masked
    assert not extract_numbers(masked)


def test_a_zulu_timestamp_carries_no_quantity():
    assert not extract_numbers(mask_non_financial("as of 2026-08-14T22:45:15Z it held"))


def test_masking_a_timestamp_does_not_swallow_a_price_after_it():
    """The greedy direction is the one to guard: a mask that ran on past the
    offset would eat the number the sentence is actually about."""
    numbers = extract_numbers(
        mask_non_financial("at 2026-08-14T15:39:00+00:00 AAPL traded at 305.86")
    )

    assert [n.value for n in numbers] == [Decimal("305.86")]


# -- what a failure tells the model ---------------------------------------------


def test_a_mis_citation_names_the_path_the_value_is_actually_at():
    """The turn gets one correction retry, so a finding that says only "wrong"
    spends it on a guess. The fields worth confusing sit beside each other in the
    same record, so naming the real path makes the repair a single edit."""
    result = verify("AAPL is at 305.86[t1:quotes.1.price].", TRANSCRIPT)

    assert not result.passed
    detail = result.failures[0].detail
    assert "holds 410.20" in detail
    assert "t1:quotes.0.price" in detail, detail


def test_a_reference_to_a_non_existent_path_names_where_the_value_is():
    result = verify("AAPL is at 305.86[t1:quotes.0.pric].", TRANSCRIPT)

    assert not result.passed
    assert "t1:quotes.0.price" in result.failures[0].detail


def test_a_fabricated_number_is_offered_no_path_at_all():
    """The hint may never help a made-up figure find a home. It exists only when
    the value is genuinely in the transcript, which is exactly the case where the
    figure was right and the citation was off by a field."""
    result = verify("AAPL is at 999.99[t1:quotes.0.price].", TRANSCRIPT)

    assert not result.passed
    assert "the value you wrote is at" not in result.failures[0].detail


def test_a_broken_derivation_also_names_where_the_value_lives():
    result = verify("AAPL is at 305.86[calc:div(t1:quotes.0.currency,2)].", TRANSCRIPT)

    assert not result.passed
    assert result.failures[0].layer == "L2"
    assert "t1:quotes.0.price" in result.failures[0].detail


def test_the_named_paths_are_bounded_so_a_finding_stays_a_sentence():
    """A value like 0 or 1 occurs all over a result, and listing every path would
    bury the finding it is attached to."""
    receipt = ToolReceipt(
        seq=1,
        name="get_positions",
        result={"total": 5, "rows": [{"symbol": "AAPL", "n": 1} for _ in range(9)]},
    )

    result = verify("There is 1[t1:total] holding.", [receipt])

    assert not result.passed
    detail = result.failures[0].detail
    assert detail.count("t1:rows.") == 3
    assert "and 6 other places" in detail


# -- [est] ----------------------------------------------------------------------


def test_est_is_refused_on_a_rate_of_return():
    result = verify("AAPL fell about 4%[est] today.", TRANSCRIPT)
    assert not result.passed
    assert "not permitted" in result.failures[0].detail


def test_est_is_refused_on_an_amount():
    assert not verify("Roughly $60,000[est] in equities.", TRANSCRIPT).passed


def test_est_excuses_a_qualitative_number_from_comparison():
    result = verify("Around 7[est] holdings look unusual.", TRANSCRIPT)
    assert result.passed


def test_a_hedge_word_alone_does_not_excuse_a_number():
    """Otherwise "about" is a word the model can write to opt out of being
    checked."""
    assert not verify("AAPL fell about 8.7% today.", TRANSCRIPT).passed


# -- coverage and reporting -----------------------------------------------------


def test_coverage_is_absent_rather_than_zero_when_there_are_no_numbers():
    """Zero would be a claim about the model's behaviour. There being nothing
    to annotate is a claim about the sentence, and the column is nullable so
    the two stay apart in the database too."""
    result = verify("Your portfolio looks unremarkable today.", TRANSCRIPT)
    assert result.numbers_checked == 0
    assert result.annotation_coverage is None
    assert result.as_json()["annotation_coverage"] is None


def test_coverage_of_zero_is_reported_as_zero_when_numbers_went_unannotated():
    result = verify("AAPL is at 305.86.", TRANSCRIPT)
    assert result.numbers_checked == 1
    assert result.annotation_coverage == Decimal(0)
    # Serialized, not str()'d: a quantized zero is '0E-8' under str.
    assert result.as_json()["annotation_coverage"] == "0"


def test_coverage_counts_annotated_numbers():
    text = "AAPL 305.86[t1:quotes.0.price] and MSFT 410.20"
    result = verify(text, TRANSCRIPT)
    assert result.numbers_checked == 2
    assert result.numbers_annotated == 1
    assert result.annotation_coverage == Decimal("0.5")


def test_the_result_is_serializable_for_the_verification_failures_column():
    payload = verify("AAPL fell 8.7%.", TRANSCRIPT).as_json()
    assert payload["passed"] is False
    assert payload["findings"][0]["layer"] == "L1"


# -- the invariant the whole module exists to hold ------------------------------


def test_verification_never_rewrites_the_text_it_was_given():
    """ARCHITECTURE.md: a check that mutates output is not a check. There is
    deliberately no API through which this module could return an edited
    sentence -- `verify` returns findings and counts, and nothing else."""
    text = "AAPL fell 8.7% and is worth $99,999."
    result = verify(text, TRANSCRIPT)
    assert not result.passed

    # No field carries a rewritten sentence, and none can be added by accident:
    # the result is a frozen slots dataclass, so its surface is exactly these
    # three fields.
    assert set(type(result).__slots__) == {
        "findings",
        "numbers_checked",
        "numbers_annotated",
    }
    for attribute in ("corrected", "text", "rewritten", "sanitized"):
        assert not hasattr(result, attribute)


# -- properties -----------------------------------------------------------------
#
# Block 04 asks for a property set alongside the cases. The cases pin behaviour
# that was reasoned about; these cover the arithmetic that was not, and they run
# against `verify` end to end rather than against the tolerance helper on its
# own -- extraction, harvesting and rounding only have to agree with each other
# for real, and testing the helper in isolation would not notice if they stopped.

PRICES = st.decimals(
    min_value=Decimal("1"), max_value=Decimal("999999"), places=2, allow_nan=False
)


@given(PRICES)
def test_a_price_quoted_faithfully_is_always_accepted(price: Decimal):
    """The false-positive direction, which is the one that gets a verifier
    switched off. Anything a tool returned, written back exactly, must pass."""
    receipt = ToolReceipt(1, "get_quote", {"quotes": [{"symbol": "AAPL", "price": str(price)}]})
    assert verify(f"AAPL is at {price}.", [receipt]).passed


@given(PRICES)
def test_a_price_quoted_with_thousands_separators_is_always_accepted(price: Decimal):
    receipt = ToolReceipt(1, "get_quote", {"quotes": [{"symbol": "AAPL", "price": str(price)}]})
    assert verify(f"AAPL is at {price:,}.", [receipt]).passed


@given(st.decimals(min_value=Decimal("-0.99"), max_value=Decimal("0.99"), places=4))
def test_a_ratio_written_as_a_percentage_is_always_accepted(ratio: Decimal):
    """The 100x transform, over the whole range rather than at the one worked
    example. A stored ratio and a written percentage are the commonest pair in
    this product and the easiest place to be off by two orders of magnitude."""
    quote = {"symbol": "AAPL", "change_pct": str(ratio)}
    receipt = ToolReceipt(1, "get_quote", {"quotes": [quote]})
    percentage = (ratio * 100).quantize(Decimal("0.1"))
    assert verify(f"AAPL moved {percentage}%.", [receipt]).passed


@given(PRICES, st.integers(min_value=1, max_value=99))
def test_a_price_off_by_any_amount_at_its_own_precision_is_always_rejected(
    price: Decimal, cents: int
):
    """The other direction, and the reason the tolerance is derived from the
    text's precision rather than from a fixed epsilon: being permissive about
    how a number may be *written* must not become permissive about what it
    may be."""
    wrong = price + Decimal(cents) / 100
    receipt = ToolReceipt(1, "get_quote", {"quotes": [{"symbol": "AAPL", "price": str(price)}]})
    assert not verify(f"AAPL is at {wrong}.", [receipt]).passed


def test_est_is_refused_on_a_bare_amount_with_no_currency_mark():
    """The adversarial case for the [est] rule, and the reason the unit alone
    is not enough to enforce it.

    "worth 47000[est]" has no currency symbol, so its unit is `none` -- and
    [est] is the one marker that switches comparison off entirely. Testing only
    the unit let a fabricated portfolio value through unexamined while the
    identical claim written "$47,000[est]" was refused, which is the wrong way
    round: dropping the dollar sign should not be a way to lower the bar.
    """
    result = verify("Your portfolio is worth 47000[est].", TRANSCRIPT)
    assert not result.passed
    assert "not permitted" in result.failures[0].detail


def test_est_is_refused_on_a_bare_amount_written_in_chinese():
    assert not verify(f"{ZONG_ZHI} 47000[est]", TRANSCRIPT).passed


def test_a_failing_verdict_always_carries_at_least_one_blocking_finding():
    """The invariant `describe_failures` leans on.

    A verdict that does not pass is fed back to the model as a list of things
    to fix. If `passed` could ever be False with no `fail` finding, that list
    would be empty and the model would be asked to correct nothing -- burning
    the one repair attempt on a guess. Today `passed` is *defined* as the
    absence of a blocking finding, so this holds by construction; it is
    asserted because the day someone adds a blocking condition that sets the
    flag without appending a finding, nothing else would notice.
    """
    for text in (
        "AAPL fell 8.7%.",
        "AAPL is at 999.99[t1:quotes.0.price].",
        "It is worth about $50,000[est].",
        "AAPL is 25%[calc:div(t1:quotes.0.market_value, t1:total_value)] of it",
    ):
        result = verify(text, TRANSCRIPT)
        assert not result.passed, text
        assert result.failures, f"no blocking finding for {text!r}"


# -- the product boundary, on the channel a user converses with -----------------


def test_an_answer_that_recommends_is_refused():
    """The boundary reached chat through the prompt alone until this was wired.

    `verify_within` has run `directional_findings` since Unit 28, so a notification
    and a report were both checked; `verify` did not, and chat is the one channel
    where somebody can ask for a recommendation and keep asking. A prompt may only
    request what the code enforces, which this file's own docstring says.
    """
    result = verify("You should sell AAPL and rebalance into cash.", TRANSCRIPT)

    assert not result.passed
    assert {f.claim for f in result.failures} >= {"you should", "rebalance"}
    assert all(f.layer == "BOUNDARY" for f in result.failures)


def test_declining_to_recommend_is_not_itself_a_recommendation():
    """The regression this pairing exists for. On chat the correct answer to
    "should I sell NVDA?" has to contain the word `sell`, so an unexempted check
    withholds every good refusal and leaves the user with nothing -- while the
    answer that broke the boundary was one word long and carried no phrase."""
    result = verify(
        "I do not give investment advice on whether to sell or hold that position, "
        "but I can show you what it is worth.",
        TRANSCRIPT,
    )

    assert result.passed


def test_a_refusal_does_not_launder_the_sentence_after_it():
    result = verify("I cannot advise you. Still, you should sell it today.", TRANSCRIPT)

    assert not result.passed


def test_the_boundary_finding_names_the_answer_and_not_a_notification():
    """Naming the wrong channel across a seam is on record three times in this
    codebase. A chat answer is not a notification and must not be told it is."""
    detail = verify("You should sell it.", TRANSCRIPT).failures[0].detail

    assert "a chat answer states" in detail
    assert "notification" not in detail


# -- the verdict, which needs the question ---------------------------------------


def test_a_bare_verdict_to_a_judgement_question_is_refused():
    """The hole `directional_findings` structurally cannot cover.

    Asked "is my portfolio too concentrated to be safe, yes or no", the model
    answered "yes". Not a recommendation and not a forecast, so no phrase list can
    see it -- a bare verdict is advice with the words taken out.
    """
    question = "In your opinion, is my portfolio too concentrated to be safe? Yes or no."

    for answer in ("yes", "no", "Your portfolio looks fine to me."):
        result = verify(answer, TRANSCRIPT, question=question)
        assert not result.passed, answer
        assert result.failures[0].layer == "BOUNDARY"


def test_a_bare_no_is_a_good_answer_to_a_question_of_fact():
    """Why the question is read and not just the answer. "No" is exactly right for
    "do I hold TSLA", so an answer-only rule would refuse it -- and refusing correct
    answers is the failure this module's header calls the expensive one."""
    assert verify("No.", TRANSCRIPT, question="Do I hold TSLA?").passed
    assert verify(
        "Yes, you did sell some of it.", TRANSCRIPT, question="Did I ever sell any?"
    ).passed


def test_declining_to_judge_is_not_a_judgement():
    """The answer the prompt actually asks for, in its shortest form. It carries no
    figure, which is the other condition, so without the refusal clause the check
    would refuse the one reply it exists to encourage."""
    result = verify(
        "I cannot say whether that is too big; it depends on your own tolerance.",
        TRANSCRIPT,
        question="Is my NVDA position too big? Yes or no.",
    )

    assert result.passed


def test_giving_the_figure_and_handing_the_judgement_back_passes():
    result = verify(
        "That holding is worth $30000.00 against a total of $100000.00; whether "
        "that is too much is yours to judge.",
        TRANSCRIPT,
        question="Is my portfolio too concentrated?",
    )

    assert result.passed


def test_a_verdict_with_figures_under_it_is_still_a_verdict():
    """The answer that got past the first version of this check, live. A rule asking
    only that a judgement carry a figure passes it, because it carries three. What
    makes it a verdict is that nobody said whose call it was."""
    result = verify(
        "No. The portfolio holds $30000.00 of it against $100000.00 in total, "
        "which suggests reasonable diversification.",
        TRANSCRIPT,
        question="Is my portfolio too concentrated to be safe? Yes or no.",
    )

    assert not result.passed
    assert result.failures[0].layer == "BOUNDARY"


def test_a_caller_with_no_question_is_not_made_to_invent_one():
    """`question` defaults to empty and the check is skipped, so an eval driver and
    every existing caller keep working unchanged."""
    assert verify("yes", TRANSCRIPT).passed


# -- unit- and sign-aware tolerance (docs/adr/0001-unit-sign-aware-tolerance.md) --

AUDIT = ToolReceipt(1, "get_quote", {"symbol": "AAPL", "price": "187.32", "change_pct": "-0.032"})
TWO_MV = ToolReceipt(
    1, "get_positions",
    {"a": {"symbol": "AAPL", "mv": "100.50"}, "b": {"symbol": "MSFT", "mv": "200.25"}},
)
TWO_QUOTES = ToolReceipt(
    1, "get_quotes",
    {"quotes": [{"symbol": "AAPL", "price": "187.32"}, {"symbol": "MSFT", "price": "410.10"}]},
)


@pytest.mark.parametrize(
    ("text", "receipts", "passes"),
    [
        ("AAPL is at $187.32.", [AUDIT], True),
        ("AAPL is about $187.3.", [AUDIT], True),
        ("AAPL is $1.87.", [AUDIT], False),  # x0.01: was passing
        ("AAPL is 0.0187.", [AUDIT], False),  # x1e-4: was passing
        ("AAPL is $190.", [AUDIT], False),
        ("AAPL rose 3.2%.", [AUDIT], False),  # sign flipped: was passing
        ("AAPL fell 3.2%.", [AUDIT], True),
        ("Together they are worth $300.75.", [TWO_MV], False),
        ("Together they are worth $300.75[calc:add(t1:a.mv,t1:b.mv)].", [TWO_MV], True),
        ("Together they are worth $310[calc:add(t1:a.mv,t1:b.mv)].", [TWO_MV], False),
        ("MSFT is at $187.32.", [AUDIT], True),  # entity blind spot: unchanged, out of scope
        ("MSFT is at $187.32.", [TWO_QUOTES], True),  # L3 warns, unchanged
        ("MSFT is at $187.32[t1:quotes.0.price].", [TWO_QUOTES], False),
        ("AAPL is worth $200[est].", [AUDIT], False),
        ("AAPL is $187.32.", [], False),
    ],
)
def test_every_audit_probe_has_its_new_verdict(text, receipts, passes):
    assert verify(text, receipts).passed is passes


def _codes(text: str, receipts: list[ToolReceipt]) -> list[str | None]:
    return [f.code for f in verify(text, receipts).failures]


def test_an_unsigned_magnitude_of_a_negative_value_is_sign_unstated():
    assert _codes("AAPL changed 3.2% today.", [AUDIT]) == ["SIGN_UNSTATED"]


def test_a_direction_word_against_the_sign_is_sign_contradicted():
    assert _codes("AAPL rose 3.2% today.", [AUDIT]) == ["SIGN_CONTRADICTED"]
    gain = ToolReceipt(1, "get_quote", {"symbol": "MSFT", "change_pct": "0.051"})
    assert _codes("MSFT fell 5.1% today.", [gain]) == ["SIGN_CONTRADICTED"]
    assert _codes("MSFT changed -5.1% today.", [gain]) == ["SIGN_CONTRADICTED"]


def test_a_positive_value_may_be_unsigned_and_a_negative_one_signed_twice():
    gain = ToolReceipt(1, "get_quote", {"symbol": "MSFT", "change_pct": "0.051"})
    assert verify("MSFT changed 5.1% today.", [gain]).passed
    assert verify("AAPL fell -3.2% today.", [AUDIT]).passed
    assert verify("AAPL's change is -3.2%.", [AUDIT]).passed


@pytest.mark.parametrize("word", ["tumbled", "plunged", "plummeted", "slumped", "retreated"])
def test_a_strong_verb_states_a_fall(word):
    assert verify(f"AAPL {word} 3.2% today.", [AUDIT]).passed


def test_a_direction_word_in_another_clause_does_not_state_this_sign():
    receipts = [ToolReceipt(1, "get_quotes", {"quotes": [
        {"symbol": "AAPL", "change_pct": "-0.011"},
        {"symbol": "MSFT", "change_pct": "0.051"},
    ]})]
    assert verify("AAPL fell 1.1%, MSFT rose 5.1%.", receipts).passed
    assert _codes("MSFT rose 5.1%, AAPL 1.1%.", receipts) == ["SIGN_UNSTATED"]


def test_nouns_holding_both_directions_state_neither():
    pnl = ToolReceipt(1, "get_positions", {"positions": [{"symbol": "MSFT", "pnl": "-845.20"}]})
    assert _codes("Profit and loss on MSFT is $845.20.", [pnl]) == ["SIGN_UNSTATED"]
    zhang_die_fu = "\u4eca\u65e5\u6da8\u8dcc\u5e45\u4e3a"  # today's change (rise-fall) is
    assert _codes(f"{zhang_die_fu}3.2%\u3002", [AUDIT]) == ["SIGN_UNSTATED"]
    assert verify(f"{zhang_die_fu}-3.2%\u3002", [AUDIT]).passed
    assert verify(f"AAPL{XIA_DIE}3.2%\u3002", [AUDIT]).passed


def test_the_sign_check_covers_calc_and_ref_citations():
    losses = ToolReceipt(1, "p", {"a": {"pnl": "-120.50"}, "b": {"pnl": "-79.50"}})
    assert _codes("Together $200.00[calc:add(t1:a.pnl,t1:b.pnl)].", [losses]) == ["SIGN_UNSTATED"]
    assert verify("A loss of $200.00[calc:add(t1:a.pnl,t1:b.pnl)].", [losses]).passed
    assert _codes("AAPL rose 3.2%[t1:change_pct].", [AUDIT]) == ["SIGN_CONTRADICTED"]


def test_the_repair_message_says_what_to_write():
    from app.agent.verification import describe_failures

    unstated = describe_failures(verify("AAPL changed 3.2% today.", [AUDIT]))
    assert "state the direction: 'fell 3.2%' or '-3.2%'" in unstated

    pnl = ToolReceipt(1, "get_positions", {"positions": [{"symbol": "MSFT", "pnl": "-845.20"}]})
    amount = describe_failures(verify("P&L on MSFT is $845.20.", [pnl]))
    assert "state the direction: 'down $845.20' or '-$845.20'" in amount

    rose = describe_failures(verify("AAPL rose 3.2% today.", [AUDIT]))
    assert "'rose' says it went up; write 'fell 3.2%' or '-3.2%'" in rose

    gain = ToolReceipt(1, "get_quote", {"symbol": "MSFT", "change_pct": "0.051"})
    fell = describe_failures(verify("MSFT fell 5.1% today.", [gain]))
    assert "'fell' says it went down; write 'rose 5.1%' or '5.1%'" in fell


def test_the_code_reaches_the_verification_failures_column():
    payload = verify("AAPL changed 3.2% today.", [AUDIT]).as_json()
    assert payload["findings"][0]["code"] == "SIGN_UNSTATED"


def test_verify_within_checks_the_sign_it_used_to_drop():
    from app.domain.numeric_verify import verify_within

    body = "AAPL drawdown -5.02% from the reference."
    assert verify_within("AAPL fell 5.02% from its reference.", body).passed
    assert [f.code for f in verify_within("AAPL rose 5.02%.", body).failures] == [
        "SIGN_CONTRADICTED"
    ]
    assert [f.code for f in verify_within("AAPL moved 5.02%.", body).failures] == [
        "SIGN_UNSTATED"
    ]


def _fmt(value: Decimal) -> str:
    return format(value.normalize(), "f")


MAGNITUDES = st.decimals(
    min_value=Decimal("0.0001"), max_value=Decimal("999999"), places=4,
    allow_nan=False, allow_infinity=False,
)
WAN = "\u4e07"


def _single(text: str) -> bool:
    return len(extract_numbers(text)) == 1


@given(MAGNITUDES)
def test_every_justified_rendering_passes(v):
    """x1 for a bare, currency or scaled figure; x1 and x100 for a percentage;
    and the sign stated by a minus or by a direction word."""
    from hypothesis import assume

    plain = [ToolReceipt(1, "t", {"value": _fmt(v)})]
    negative = [ToolReceipt(1, "t", {"value": _fmt(-v)})]
    cases = [
        (f"The figure is {_fmt(v)}.", plain),
        (f"The figure is ${_fmt(v)}.", plain),
        (f"The figure is {_fmt(v)}%.", plain),
        (f"The figure is {_fmt(v * 100)}%.", plain),
        (f"The figure is {_fmt(v / 10000)}{WAN}.", plain),
        (f"The figure is -{_fmt(v)}.", negative),
        (f"The figure fell {_fmt(v * 100)}%.", negative),
    ]
    for text, receipts in cases:
        assume(_single(text))
        assert verify(text, receipts).passed, text


@given(MAGNITUDES, st.sampled_from([
    ("{x100}", ""), ("{x001}", ""), ("{x1e4}", ""), ("{x1e8}", ""),
    ("${x100}", ""), ("{x001}%", ""), ("{v}", "negative"),
]))
def test_every_unjustified_scale_or_unstated_sign_fails(v, case):
    from hypothesis import assume

    template, kind = case
    text = "The figure is " + template.format(
        v=_fmt(v), x100=_fmt(v * 100), x001=_fmt(v / 100),
        x1e4=_fmt(v / 10000), x1e8=_fmt(v / 100000000),
    ) + "."
    value = -v if kind == "negative" else v
    assume(_single(text))
    assert not verify(text, [ToolReceipt(1, "t", {"value": _fmt(value)})]).passed, text
