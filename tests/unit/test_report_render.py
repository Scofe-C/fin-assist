"""`render_facts`: the one string a reader, a model and a checker all share.

Block 07 section 2. This function is simultaneously the user message a narrative
turn is given, the whitelist `verify_within` grounds that narrative against, and
-- from the delivery gate on -- the body of the mail. So the tests here are not
about formatting. They are about the three consumers agreeing, and the one that
matters most is the round trip: a figure printed in the table must be a figure the
checker admits, or a compliant narrative is rejected as a hallucination.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.domain.numeric_verify import extract_numbers, verify_within
from app.services.report import (
    _REASON_TEXT,
    FACT_UNAVAILABLE_KINDS,
    SOURCE_NAME,
    render_facts,
    unavailable,
)


def facts(**overrides: object) -> dict:
    """A complete `FactsV1`-shaped document with every section stated.

    Deliberately not a fixture from the database. The database's July has five
    risk metrics missing and no prior period, so half the branches here would
    never run; a hand-built document is the only way to render an available
    `alerts` block and an available `prev_period` in the same test suite.

    `pnl.total` carries the real eighteen-place tail off `Position.realized_pnl`,
    because that value is the reason this renderer quantizes at all.
    """
    document = {
        "facts_version": "1.0.0",
        "period": {
            "kind": "monthly",
            "start": "2026-07-01",
            "end": "2026-07-31",
            "calendar": "XNYS",
            "sessions_count": 22,
            "partial": False,
        },
        "base_currency": "USD",
        "data_quality": {
            "coverage": "0.9091",
            "covered_sessions": 20,
            "stale_instruments": unavailable("not_meaningful_for_closed_period"),
            "fx_as_of": "2026-07-31",
            # **Symbols, not dates.** `series.PnlSeries.incomplete` is "the
            # instruments that withheld at least one day". The first version of this
            # fixture held ISO dates, and two renderings were built on top of it
            # before anything read the field's own docstring.
            "missing_bars": ["SOLUSDT", "BTCEUR"],
        },
        "value": {
            "start": "172430.54345218",
            "end": "205973.0482415",
            "net_flow": "15717.6862",
            "twr": "0.08479618",
            "mwr": unavailable("not_implemented"),
        },
        "pnl": {
            "total": "16227.03338931999999999991",
            "realized": "-654.18",
            "unrealized_change": "16881.21338931999999999991",
            "dividends": "0",
            "fees": "12.5",
            "fx_effect": unavailable("not_implemented"),
        },
        "attribution": [
            {
                "symbol": "MSFT",
                "contribution": "4495.88",
                "weight_avg": "0.07851703",
                "return": "0.24583132",
            },
            {
                "symbol": "SOLUSDT",
                "contribution": "-19.2",
                "weight_avg": "0.00908696",
                "return": "-0.01085924",
            },
        ],
        "benchmark": unavailable("no_benchmark"),
        "risk": {
            "portfolio_sigma_ann": "0.1834",
            "max_drawdown": unavailable("not_implemented"),
            "var95_1d": "0.0219",
            "hhi": "0.2041",
            "top1_weight": "0.3528",
            "avg_pairwise_corr": unavailable("not_enough_holdings"),
        },
        "risk_context": unavailable("no_benchmark"),
        "alerts": {
            "available": True,
            "fired": 3,
            "by_rule": [{"rule_key": "btc-drawdown-dev", "fired": 3}],
            "unresolved": [{"rule_key": "btc-drawdown-dev", "symbol": "BTCUSDT"}],
        },
        "positions": {
            "opened": [{"symbol": "NVDA", "quantity_end": "12"}],
            "closed": [{"symbol": "TSLA", "realized_change": "-812.4"}],
            "count_end": 9,
        },
        "prev_period": {
            "twr": "0.0231",
            "pnl_total": "4102.77",
            "hhi": "0.1998",
            "portfolio_sigma_ann": "0.1602",
        },
        # Facts 1.2.0's section. **No figure anywhere inside it**, and `goals` in
        # particular is prose with no number: this document also drives the
        # round-trip test that every printed figure is grounded, so a number here
        # would build section 3.5's accepted risk into a test that is about
        # something else and fail it for the wrong reason. That case has its own
        # local document beside its own test.
        "preferences": {
            "snapshot": {
                "report_focus": {
                    "value": "risk",
                    "source": "form",
                    "status": "active",
                    "inference_strength": None,
                    "seen_at": "2026-08-01T09:00:00+00:00",
                    "evidence_quote": None,
                },
                "goals": {
                    "value": "retire early and stop reading these",
                    "source": "form",
                    "status": "active",
                    "inference_strength": None,
                    "seen_at": "2026-08-01T09:00:00+00:00",
                    "evidence_quote": None,
                },
            },
            "focus_applied": True,
        },
    }
    document.update(overrides)  # type: ignore[arg-type]
    return document


# -- the round trip, which is what the whole gate rests on ----------------------


def test_every_figure_it_prints_is_a_figure_the_checker_admits():
    """Quote the table back at itself and nothing may be reported as invented.

    This is the property `report@1` is written against. `verify_within` compares
    Decimal values with no tolerance, so any figure the renderer prints in a form
    the extractor reads differently -- a stray thousands separator, a currency mark
    it does not know, a scale applied on one side only -- would be refused the
    moment a model copied it correctly. That failure is indistinguishable in the
    log from a hallucination, which is why it is checked here rather than trusted.
    """
    table = render_facts(facts())
    quoted = " ".join(number.raw for number in extract_numbers(table))

    verdict = verify_within(quoted, table, source_name=SOURCE_NAME)

    assert verdict.passed, [f"{f.claim}: {f.detail}" for f in verdict.failures]
    assert verdict.numbers_checked > 30


def test_a_ratio_may_be_quoted_as_a_percentage_or_as_itself():
    """Both forms are printed, and the reason is that neither implies the other.

    `verify_within` admits no scale change: `0.08479618` and `8.48%` are two
    unrelated numbers to it. So whichever form the table omitted would be a form a
    narrative could not legally write, however correct it was. This is Unit 28's
    "widen `rendered`" conclusion applied to renderings rather than to content.
    """
    table = render_facts(facts())

    assert "8.48% (ratio 0.08479618)" in table
    for form in ("8.48%", "0.08479618"):
        assert verify_within(f"the return was {form}", table).passed


def test_a_re_rounded_figure_is_refused():
    """The prompt's "never re-round" sentence, and the code that enforces it.

    A prompt rule with no enforcing counterpart is a wish -- `prompts.py` says so
    in its own docstring -- so the pairing is asserted rather than assumed.
    """
    table = render_facts(facts())

    verdict = verify_within("the return was 8.5%", table, source_name=SOURCE_NAME)

    assert not verdict.passed
    assert SOURCE_NAME in verdict.failures[0].detail
    # And the finding names this document rather than Unit 28's. The string is not
    # cosmetic: `describe_failures` joins it into the one correction message the
    # loop sends, so a wrong noun sends the model looking for a notification.
    assert "notification body" not in verdict.failures[0].detail


def test_a_directional_sentence_is_refused_even_with_correct_figures():
    """The product boundary does not care that the arithmetic is right.

    Unit 28's real turn produced a paragraph in which every figure was correct and
    grounded and the prose was still unpublishable. Grounding and boundary are two
    checks and a narrative has to pass both.
    """
    table = render_facts(facts())

    verdict = verify_within(
        "MSFT contributed 4495.88 and looks oversold; we recommend adding to your position.",
        table,
        source_name=SOURCE_NAME,
    )

    assert not verdict.passed
    assert {f.layer for f in verdict.failures} == {"BOUNDARY"}


# -- precision -------------------------------------------------------------------


def test_the_ledgers_eighteen_place_tail_does_not_reach_the_table():
    """`facts` holds full precision; this holds what a reader and a checker share.

    `Position.realized_pnl` lands on `ledger._divide`'s eighteen-place scale, so a
    frozen document really does carry `16227.03338931999999999991`. Printing that
    would force a narrative to reproduce twenty digits exactly or be reported as
    having invented a number, which is not a choice worth offering.
    """
    table = render_facts(facts())

    assert "  Total change                   16227.03" in table
    assert "16227.03338931999999999991" not in table
    # And the quantized form is the one the checker now admits, so the two moves
    # are one move.
    assert verify_within("total change was 16227.03", table).passed


def test_quantizing_does_not_break_the_identity_the_note_describes():
    """Realised plus unrealised is the total, in the rendered figures too.

    Not a coincidence worth relying on in general -- two independently rounded
    addends need not sum to the rounded total -- which is exactly why the table
    tells the reader the relationship in words instead of leaving it to be
    inferred, and why the prompt forbids adding figures at all.
    """
    # Scoped to the P&L block: `prev_period` prints a "Total change" of its own,
    # which is the point of that section and would otherwise be counted here.
    block = render_facts(facts()).split("PROFIT AND LOSS")[1].split("CONTRIBUTION")[0]
    values = {
        line.split()[-1]
        for line in block.splitlines()
        if line.startswith(("  Total change", "  Realised", "  Unrealised change"))
    }

    assert values == {"16227.03", "-654.18", "16881.21"}
    assert Decimal("-654.18") + Decimal("16881.21") == Decimal("16227.03")


# -- absence ---------------------------------------------------------------------


def test_every_reason_token_has_words_and_no_token_reaches_a_reader():
    """The closed set and its phrasing move together.

    A token added to `FACT_UNAVAILABLE_KINDS` without a phrase here would render as
    itself -- `metric_not_computed` in the middle of an English sentence reads as
    deliberate, which is worse than a blank. Equality rather than a subset, so a
    phrase for a token that no longer exists is also caught.
    """
    assert set(_REASON_TEXT) == set(FACT_UNAVAILABLE_KINDS)

    table = render_facts(facts())
    for token in FACT_UNAVAILABLE_KINDS:
        assert token not in table


@pytest.mark.parametrize(
    "section",
    ["mwr", "fx_effect", "max_drawdown", "benchmark", "risk_context"],
)
def test_a_withheld_figure_is_present_and_says_why(section: str):
    """Missing is not zero, all the way into prose.

    Every uncomputable section appears in the rendering carrying its own reason.
    That is what makes `report@1` able to ask for the withheld figures to be named:
    the reasons are inside the whitelist, so saying them is grounded rather than
    invented.
    """
    table = render_facts(facts())
    labels = {
        "mwr": "Money-weighted return",
        "fx_effect": "Currency effect",
        "max_drawdown": "Maximum drawdown",
        "benchmark": "Benchmark comparison",
        "risk_context": "Risk versus benchmark",
    }
    line = next(li for li in table.splitlines() if labels[section] in li)

    assert "not available -- " in line
    assert line.split("not available -- ")[1].strip()


def test_two_absences_on_one_section_keep_their_own_reasons():
    """Unit 23's rule, surviving the trip into prose.

    `max_drawdown` is unimplemented and `avg_pairwise_corr` has too few holdings.
    Both are blank figures under one RISK heading and they send a reader to two
    different places, so a shared "not available" line would destroy the only
    useful part of either.
    """
    table = render_facts(facts())
    drawdown = next(li for li in table.splitlines() if "Maximum drawdown" in li)
    correlation = next(li for li in table.splitlines() if "pairwise correlation" in li)

    assert "not implemented" in drawdown
    assert "too few holdings" in correlation


def test_alerts_distinguishes_a_quiet_period_from_an_unobserved_one():
    """`fired: 0` and "we were not watching" are the two claims this section exists
    to keep apart, and the rendering is where a reader finally meets them.

    A quiet period must report zero as a **measurement**. A rendering that printed
    the same words for both would satisfy every "is not zero" test in the codebase
    while telling a reader nothing.
    """
    quiet = render_facts(
        facts(alerts={"available": True, "fired": 0, "by_rule": [], "unresolved": []})
    )
    unobserved = render_facts(
        facts(alerts=unavailable("system_not_running_in_period"))
    )

    fired = next(li for li in quiet.splitlines() if "Times an alert fired" in li)
    assert fired.split()[-1] == "0"
    assert "nothing was still firing at the period end" in quiet
    assert "not available -- this system was not observing" in unobserved
    assert "Times an alert fired" not in unobserved


def test_a_period_before_the_first_trade_says_so_before_any_figure():
    """`partial` is the one flag that changes how every opening figure reads.

    Without the sentence, an opening value of 0.00 looks like a portfolio that lost
    everything rather than one that did not exist yet.
    """
    table = render_facts(facts(period={**facts()["period"], "partial": True}))

    assert "begins before this portfolio's first trade" in table


# -- stability -------------------------------------------------------------------


def test_the_same_document_renders_the_same_string():
    """Determinism, for the same reason `facts` is frozen.

    Two narratives can only be compared if the figures under them did not move,
    and from this gate on the narrative is written against the *rendering* rather
    than against the document. A renderer that reordered a dict would break A/B
    comparability without touching a single number.
    """
    document = facts()

    assert render_facts(document) == render_facts(document)


def test_the_instruments_that_withheld_are_named_and_labelled_as_instruments():
    """`missing_bars` holds symbols, and this line said "days" for one whole gate.

    It is inside the table a narrative is grounded against, so the model was being
    handed a list of symbols under a label claiming they were dates -- and every
    figure around it was correct, which is the failure class `verify_within` is
    documented as blind to.
    """
    table = render_facts(facts())

    assert "Instruments that withheld at least one day: SOLUSDT, BTCEUR" in table
    assert "Days with no complete valuation" not in table


def test_the_coverage_line_states_the_count_as_well_as_the_ratio():
    """The numerator, from the function that computed it.

    A reader can act on "20 of 22" and cannot act on 0.9091, and the page derived
    that count wrongly until facts 1.1.0 stated it. Dates in this line are masked
    out of the whitelist by `mask_non_financial` on both sides, so the counts are
    the only numbers it contributes.
    """
    table = render_facts(facts())

    assert "Priced-day coverage: 20 of 22 sessions priced, 90.91% (ratio 0.9091)" in table
    assert Decimal(2026) not in {abs(n.value) for n in extract_numbers(table)}


def test_a_document_written_before_the_count_existed_still_renders():
    """Facts 1.0.0 has no `covered_sessions`, and a minor bump means old rows stay
    readable. The line falls back to the ratio rather than reconstructing a count --
    reconstructing one is exactly what this field was added to stop."""
    document = facts()
    del document["data_quality"]["covered_sessions"]

    table = render_facts(document)

    assert "Priced-day coverage: 90.91% (ratio 0.9091)" in table


# -- section 3.5: the table is figures, and preferences are not figures -----------


def test_the_table_says_nothing_about_the_reader():
    """`preferences` is the one facts section this renderer skips.

    Three consumers share this string: the model's input, the whitelist, and the
    notification email. Printing the block would put a reader's stated goals into
    every mail they receive and would whitelist any figure inside them. The
    narrative reaches the snapshot the other way, as system segment [5].
    """
    document = facts()
    table = render_facts(document)

    assert "retire early" not in table
    assert "report_focus" not in table
    assert "focus_applied" not in table

    without = facts()
    del without["preferences"]
    assert render_facts(without) == table


def test_a_figure_inside_a_reader_s_goal_is_not_grounded():
    """Section 3.5's accepted risk, asserted rather than left to be discovered.

    A goal reading "reach 1000000 by 2040" puts a number in front of the model that
    is not in the table, so a summary repeating it is withheld whole. That is the
    right outcome -- the check cannot tell a copied goal from an invented figure, and
    the one thing it must never do is guess -- but it is a way for a preference to
    cost somebody their paragraph, so it is written down here.
    """
    document = facts(
        preferences={
            "snapshot": {
                "goals": {
                    "value": "reach 1000000 in the account",
                    "source": "form",
                    "status": "active",
                    "inference_strength": None,
                    "seen_at": "2026-08-01T09:00:00+00:00",
                    "evidence_quote": None,
                }
            },
            "focus_applied": False,
        }
    )
    table = render_facts(document)

    result = verify_within("Progress towards 1000000 continued.", table)

    assert not result.passed
