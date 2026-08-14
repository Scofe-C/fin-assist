"""The system prompt, checked against the code that enforces it.

A prompt is not testable the way a function is, but the interesting failure is:
it asks for something the checks do not accept, or stops asking for something
they require. Both produce a repair loop the user pays for, and neither shows up
as an error anywhere. What can be asserted is that the pairs still line up.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.agent.context import EnvironmentContext, ThreadContext, build_context
from app.agent.prompts import CHAT_SYSTEM_PROMPT, PROMPT_VERSION
from app.domain.numeric_verify import CALC_OPERATORS, ToolReceipt, verify

NAMESPACES = ("chat@", "report@", "alert_enrich@")


def flowed(text: str) -> str:
    """The prompt with its line wrapping collapsed.

    Assertions about wording must not depend on where a line happens to break;
    otherwise reflowing a paragraph fails a test that has nothing to do with
    reflowing paragraphs, and the next person deletes the assertion.
    """
    return " ".join(text.lower().split())


def test_every_calc_operator_the_evaluator_accepts_is_offered():
    """Built from CALC_OPERATORS rather than typed out, so this cannot drift.

    The asymmetry matters in one direction: an operator the evaluator accepts
    but the prompt omits is merely unused, while an operator the prompt offers
    and the evaluator rejects is a guaranteed repair loop.
    """
    for operator in CALC_OPERATORS:
        assert operator in CHAT_SYSTEM_PROMPT


def test_the_prompt_offers_no_operator_the_evaluator_would_refuse():
    for tempting in ("pow", "sqrt", "avg", "mean", "round", "abs", "eval"):
        assert f" {tempting} " not in CHAT_SYSTEM_PROMPT


def test_the_annotation_grammar_in_the_prompt_is_the_one_that_parses():
    """The worked example is lifted straight out of the prompt. If the grammar
    drifted, the example the model copies would fail every time."""
    text = (
        "Your AAPL position is down 3.2%[t1:quotes.0.change_pct] today and makes up "
        "30%[calc:pct(t1:quotes.0.market_value, t1:total_value)] of the portfolio."
    )
    assert flowed(text.split(" today")[0]) in flowed(CHAT_SYSTEM_PROMPT)

    receipts = [
        ToolReceipt(
            seq=1,
            name="get_quote",
            result={
                "quotes": [{"symbol": "AAPL", "change_pct": "-0.032", "market_value": "30000"}],
                "total_value": "100000",
            },
        )
    ]
    result = verify(text, receipts)
    assert result.passed, result.findings
    assert result.numbers_annotated == 2


def test_the_prompt_states_the_est_rule_the_code_enforces():
    """`[est]` on money or a return is refused outright. A prompt that invited
    it would produce answers the checks reject for a reason the model was told
    was acceptable."""
    assert "[est] must never appear on an amount of money or on a rate of return" in flowed(
        CHAT_SYSTEM_PROMPT
    )
    # And the code does refuse it.
    receipts = [ToolReceipt(seq=1, name="get_quote", result={"quotes": []})]
    assert not verify("It is worth about $50,000[est].", receipts).passed


def test_the_prompt_says_hedging_does_not_lower_the_bar():
    """Otherwise "about" is a word the model can write to opt out of being
    checked, which is exactly what numeric_verify refuses to allow."""
    assert "about 8%" in flowed(CHAT_SYSTEM_PROMPT)


def test_the_product_boundary_is_stated():
    """No directional output. Enforced by the run failing rather than by
    rewriting a recommendation into a milder one, so the prompt is where the
    model finds out."""
    lowered = flowed(CHAT_SYSTEM_PROMPT)
    assert "do not recommend buying, selling or holding" in lowered
    assert "do not predict a price, a direction or a return" in lowered


def test_missing_is_not_zero_reaches_the_model_too():
    assert "is not zero" in flowed(CHAT_SYSTEM_PROMPT)


def test_the_version_names_a_registered_namespace():
    assert PROMPT_VERSION.startswith(NAMESPACES)
    assert PROMPT_VERSION.split("@")[1].isdigit()


def test_the_prompt_is_ascii():
    """scripts/check_ascii_source.py already scans app/, but this one is worth
    asserting where it is used: the prompt is the head of the cached prefix, and
    an encoding surprise there changes bytes nobody edited."""
    assert CHAT_SYSTEM_PROMPT.isascii()


def test_the_prompt_sits_at_the_head_of_the_cached_prefix():
    """Segment [1]. Everything the provider caches begins here, so a change to
    this text invalidates every prefix -- which is what bumping prompt_version
    is for."""
    prompt = build_context(
        ThreadContext(
            system_prompt=CHAT_SYSTEM_PROMPT,
            prompt_version=PROMPT_VERSION,
            toolset_version="1",
            tool_definitions=[],
            environment=EnvironmentContext(
                now=datetime(2026, 8, 14, tzinfo=UTC),
                base_currency="USD",
                timezone="America/New_York",
            ),
        )
    )
    assert prompt.system[0]["text"] == CHAT_SYSTEM_PROMPT
    assert not prompt.system[0].get("_volatile")
