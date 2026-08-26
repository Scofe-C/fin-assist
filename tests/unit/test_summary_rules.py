"""`domain.summary`: what a compaction summary may not contain.

The rule is one line in ARCHITECTURE.md section 6 -- summaries never restate specific
numbers -- and until Unit 47 it had no enforcer because there was no summary. Block 04
calls the failure it prevents the most insidious correctness risk in the project: a
figure that lands in a summary is a fact with no `as_of` and no tool call behind it, and
it walks past every staleness check there is.

Two things these tests are careful about.

**The rule is stricter than `numeric_verify`'s, deliberately, and the tests say so by
checking the cases where the two disagree.** An answer is checked against a transcript,
so `mask_non_financial` lets a date through to avoid withholding a correct sentence. A
summary has no transcript, so the same masking would be the hole rather than the mercy.

**A model can actually satisfy it.** That is not a unit test's business, but it is the
premise of the whole layer, so it was measured before this file was written: a real
provider, given `SUMMARIZER_PROMPT` and a four-turn conversation full of prices,
returned 249 characters with no digit and no marker in them.
"""

from __future__ import annotations

import pytest

from app.domain import summary


def kinds(text: str) -> list[str]:
    return [defect.kind for defect in summary.defects_in(text)]


def fragments(text: str) -> list[str]:
    return [defect.fragment for defect in summary.defects_in(text)]


# -- the number rule ---------------------------------------------------------


def test_a_clean_summary_has_no_defects():
    text = (
        "The user asked about the price of bitcoin and what they paid for it, then said "
        "they only care about the US equities. They wanted to know whether any rule is "
        "close to firing."
    )
    assert summary.defects_in(text) == ()
    assert summary.acceptable(text)


@pytest.mark.parametrize(
    "text",
    [
        "The portfolio is worth $412,880.14.",
        "AAPL is 19.4% of market value.",
        "They hold 224 shares.",
        "The drawdown rule is set at 5 percent.",
    ],
)
def test_any_quantity_is_a_defect(text: str):
    assert "digits" in kinds(text)
    assert not summary.acceptable(text)


def test_a_date_is_refused_exactly_like_a_price():
    """The case where this rule and `numeric_verify`'s deliberately disagree.

    `mask_non_financial` hides an ISO stamp so a correct answer is never withheld over
    one. Here the stamp is the failure: "the value on 2026-08-26" is as unanchored as
    "$412,880.14" and is what a model writes when told not to write the second. If this
    ever passes, the summary gate has started reusing the answer gate's masking.
    """
    # Three fragments, because an ISO date is three digit runs to a scanner that is not
    # allowed to recognise dates. That the repair instruction quotes all three back is
    # right: what has to leave the sentence is the date, and every part of it.
    assert fragments("They asked about the value on 2026-08-26.") == ["2026", "-08", "-26"]
    # Two, not one: "Q3" is a digit inside a name, which the rule refuses on purpose --
    # an exception for names is an exception a model negotiates with.
    assert fragments("The Q3 review covered 2026.") == ["3", "2026"]


def test_a_chinese_numeral_is_a_defect():
    """The backstop for a summary written in the wrong language.

    `SUMMARIZER_PROMPT` asks for English, and the reason it can is that the CJK numeral
    vocabulary overlaps ordinary words -- so a Chinese summary is almost certain to be
    refused here. That is the intended outcome and a surprising one to meet without a
    test naming it.
    """
    # "three thousand" with no unit after it, which `numeric_verify._CJK_NUMBER_RE`
    # would not see: that pattern requires a percentage or scale marker, and a bare
    # amount has none. Written as escapes because `check_ascii_source.py` scans tests
    # too -- `frontend/messages/` is the one place non-ASCII belongs.
    three, thousand = chr(0x4E09), chr(0x5343)
    assert kinds(f"they mentioned {three}{thousand}") == ["cjk_numeral"]


def test_the_scanner_is_the_unmasked_reading_of_the_shared_one():
    """One scanner, two biases -- and this asserts the strict one is really in use.

    `extract_numbers(mask=True)` finds nothing in either sentence below, because a bare
    year and a duration are both masked. Finding them here is the whole difference
    between the two entry points.
    """
    from app.domain.numeric_verify import extract_numbers

    for text in ("the past 3 months", "in 2026"):
        assert extract_numbers(text) == []
        assert kinds(text) == ["digits"]


# -- the marker rule ---------------------------------------------------------


def test_a_receipt_marker_is_a_defect_of_its_own_kind():
    """Not merely a number: a copied ref resolves to the *wrong* call, not to nothing.

    History goes back into the prompt raw, so the turns being summarized are full of
    `[t1:...]`. In the turn that reads the summary, `t1` names that turn's first tool
    call -- so a marker carried across does not dangle, it points somewhere plausible
    and wrong.
    """
    assert kinds("They asked about the price[t1:quotes.0.price].") == ["marker"]
    assert kinds("They set a preference [pref:goals=\"income\"].") == ["marker"]


def test_a_marker_is_reported_once_and_not_as_three_fragments():
    """The repair instruction quotes fragments back, so they have to map to edits.

    `[t1:quotes.0.price]` contains two digit runs. Reporting those beside the marker
    turns one problem into three things to remove, and a model given three rewrites more
    than it needs to.
    """
    assert fragments("worth $412,880.14[t1:quotes.0.price] today") == [
        "$412,880.14",
        "[t1:quotes.0.price]",
    ]


def test_a_malformed_bracket_is_refused_too():
    """Stricter than the grammar on purpose: `split_annotations` would call this prose."""
    # No closing bracket, so no marker -- and the sentence is otherwise clean, which is
    # what makes the second assertion about the bracket rather than about the digit in
    # a ref. `[tx` rather than `[t9` for exactly that reason.
    assert kinds("they asked [tx about it") == []
    assert kinds("they asked [tx about] it") == ["marker"]


# -- the vocabulary and the empty case ---------------------------------------


def test_defects_come_back_in_document_order():
    text = "worth 100 dollars[t1:x], up 5%"
    assert [defect.start for defect in summary.defects_in(text)] == sorted(
        defect.start for defect in summary.defects_in(text)
    )
    assert kinds(text) == ["digits", "marker", "digits"]


def test_every_kind_this_module_can_produce_is_in_the_closed_set():
    """A kind absent from `DEFECT_KINDS` is one no caller can write copy for."""
    produced = set(kinds("100 [t1:x] " + chr(0x4E09)))
    assert produced <= set(summary.DEFECT_KINDS)
    assert produced == set(summary.DEFECT_KINDS)


def test_an_empty_summary_is_unacceptable_with_nothing_to_quote_back():
    """Emptiness is not a defect kind, because a repair instruction cannot name it.

    The caller has to tell the two apart: a summary with defects gets one repair
    attempt naming them, and a provider that returned nothing gets no second chance
    bought on hope.
    """
    for text in ("", "   ", "\n"):
        assert not summary.acceptable(text)
        assert summary.defects_in(text) == ()


def test_describe_quotes_the_fragments_rather_than_counting_them():
    text = summary.describe(summary.defects_in("worth $412,880.14, up 5%"))
    assert "$412,880.14" in text and "5%" in text
    assert summary.describe(()) == ""
