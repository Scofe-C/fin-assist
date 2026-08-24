"""The system prompt, checked against the code that enforces it.

A prompt is not testable the way a function is, but the interesting failure is:
it asks for something the checks do not accept, or stops asking for something
they require. Both produce a repair loop the user pays for, and neither shows up
as an error anywhere. What can be asserted is that the pairs still line up.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.agent.context import EnvironmentContext, ThreadContext, build_context
from app.agent.prompts import (
    CHAT_SYSTEM_PROMPT,
    PROMPT_VERSION,
    REPORT_PROMPT_VERSION,
    REPORT_SYSTEM_PROMPT,
)
from app.domain import pref_annotation
from app.domain.numeric_verify import (
    CALC_OPERATORS,
    ToolReceipt,
    split_annotations,
    verify,
    verify_within,
)
from app.domain.preferences import PREF_KEYS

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


def test_the_preference_marker_in_the_prompt_is_the_one_that_parses():
    """The same claim as the annotation example above, for the second grammar this
    prompt teaches. The example is lifted out of the prompt and run through the
    parser, so a model copying what it was shown cannot be the thing that fails."""
    example = (
        '[pref:exclusions+="defense" | strength=stated '
        '| quote="I don\'t want defense stocks"]'
    )
    assert example in CHAT_SYSTEM_PROMPT

    _, annotations = split_annotations(f"Noted. {example}")
    markers = [a for a in annotations if a.kind == "pref"]
    assert len(markers) == 1
    assert isinstance(pref_annotation.parse(markers[0].payload), pref_annotation.PrefProposal)


def test_the_prompt_offers_no_preference_key_the_code_does_not_hold():
    """The keys are listed in the prompt and closed in `domain/preferences`. A key
    offered here and absent there is a marker refused as `unknown_key` every time,
    which is a repair loop the reader pays for and the model cannot see."""
    line = next(one for one in CHAT_SYSTEM_PROMPT.splitlines() if one.startswith("  key"))
    named = {word.strip(" ,") for word in line.split("one of:")[1].split()}
    assert named == set(PREF_KEYS)


def test_the_prompt_says_a_proposal_takes_effect_only_when_confirmed():
    """Section 3.1: everything from chat is `proposed`, however certain the model
    is. The enforcing counterpart is `active_for`'s WHERE clause, so this sentence
    is describing a structure rather than asking for restraint -- but a model told
    otherwise would tell the user their preference was saved, which is the one
    visible way this can be wrong."""
    lowered = flowed(CHAT_SYSTEM_PROMPT)
    assert "it takes effect only once they confirm it on a card" in lowered
    assert "do not tell them it is saved" in lowered
    assert "do not say you have noted or remembered it" in lowered


def test_the_prompt_asks_for_a_verbatim_quote_because_that_is_what_is_checked():
    """`user_message_quoting` matches the quote against the user's own messages, so
    a paraphrase is discarded. A prompt that did not say so would produce markers
    that are silently dropped, which looks to a developer like a parser bug."""
    lowered = flowed(CHAT_SYSTEM_PROMPT)
    assert "copied exactly from their own message" in lowered
    assert "checked against what the user actually wrote" in lowered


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


# -- report@ --------------------------------------------------------------------
#
# The third namespace, and the first prompt in this file whose enforcing
# counterpart is `verify_within` rather than `verify`. The two give different
# guarantees and a rule written against the wrong one is a wish: `verify` tolerates
# a scale change through `renderings`, `verify_within` does not, and half of
# `report@1` exists because of that difference.


def test_the_report_version_names_a_registered_namespace():
    assert REPORT_PROMPT_VERSION.startswith(NAMESPACES)
    name, _, number = REPORT_PROMPT_VERSION.partition("@")
    assert name == "report"
    assert number.isdigit()


def test_the_report_prompt_is_ascii():
    """Source language, and the failure it prevents is not hypothetical. A prompt
    is read by `configparser`-adjacent tooling nowhere, but it is read by the same
    gate as every other file here, and a non-ASCII byte in one would fail CI in a
    place whose traceback points at the parser."""
    REPORT_SYSTEM_PROMPT.encode("ascii")


def test_the_report_prompt_forbids_re_rounding_and_the_code_enforces_it():
    """The pairing `prompts.py`'s own docstring demands.

    `verify_within` compares Decimal values with no tolerance, so a re-round is
    reported exactly like an invention. That is a harsh rule and the prompt has to
    state it plainly, or the model will do the natural thing and tidy `8.48%` to
    `8.5%` in a sentence that is otherwise perfect.
    """
    flowed_prompt = flowed(REPORT_SYSTEM_PROMPT)
    assert "do not round" in flowed_prompt
    assert "do not rescale" in flowed_prompt

    source = "Time-weighted return 8.48% (0.08479618)"
    assert verify_within("the return was 8.48%", source).passed
    assert not verify_within("the return was 8.5%", source).passed


def test_the_report_prompt_forbids_markers_that_would_point_at_nothing():
    """No tools are offered on this pipeline, so any annotation is a failure.

    The rule is in the prompt because the model has no other way to know: the chat
    prompt spends a whole section teaching the marker grammar, and a model that has
    seen that dialect will reach for it unless told not to.
    """
    assert "[t1:" in REPORT_SYSTEM_PROMPT
    assert flowed("Do not mark figures with provenance markers") in flowed(
        REPORT_SYSTEM_PROMPT
    )
    assert not verify_within("the return was 8.48%[t1:value.twr]", "8.48%").passed


def test_the_report_prompt_states_the_product_boundary():
    """Same boundary as chat and alert_enrich, and it is checked by the same code
    on all three -- `directional_findings`, which `verify_within` calls."""
    flowed_prompt = flowed(REPORT_SYSTEM_PROMPT)
    for refusal in ("do not recommend", "do not predict", "oversold"):
        assert refusal in flowed_prompt


def test_the_report_prompt_asks_for_the_withheld_figures_to_be_named():
    """Grounded, and that is why it may be asked for at all.

    `render_facts` prints every refusal in words, so the reasons are inside the
    whitelist. Asking the model to name them is asking it to copy something it can
    see -- unlike Unit 28's version 1, which asked for two things the checker could
    say nothing about and got two confident inventions.
    """
    flowed_prompt = flowed(REPORT_SYSTEM_PROMPT)
    assert "group the withheld figures by the reason the table gives" in flowed_prompt

    source = "Money-weighted return not available -- not implemented in this build"
    assert verify_within(
        "The money-weighted return is not implemented in this build.", source
    ).passed


def test_the_report_prompt_forbids_adding_the_memo_lines():
    """The double-count `services/report`'s docstring warns about.

    No check can catch it: `dividends`, `fees` and `total` are all grounded
    figures, so a sentence adding them is made entirely of legal numbers. The
    prompt and the rendered note are the only two defences there are, which is
    exactly why both exist.
    """
    flowed_prompt = flowed(REPORT_SYSTEM_PROMPT)
    assert "do not add figures together" in flowed_prompt
    assert "do not add dividends or fees to the total change" in flowed_prompt


def test_the_first_two_paragraphs_are_asked_to_stand_alone():
    """Block 07 section 2.6 sends only the first two paragraphs in the mail.

    A structural requirement the model cannot infer, and one nothing downstream can
    repair: the email builder takes a prefix, so if the third paragraph carried the
    conclusion the mail would end mid-thought.
    """
    assert "first two paragraphs" in flowed(REPORT_SYSTEM_PROMPT)


def test_the_report_prompt_forbids_writing_about_the_report():
    """Found by the first real `report@1` turn, which nothing else could have found.

    The draft told the model that the table was ranked best first "rather than
    judging it yourself". The model dutifully wrote that sentence into the report
    -- "Holdings are ranked by contribution, with the best performing first and the
    worst last" -- and then listed all nine of them, which is the table again in
    prose. Every figure was grounded and verification passed; nothing in this suite
    or in `verify_within` had anything to say about it.

    So the structural instruction stays and a rule joins it. This is the same
    lesson as `alert_enrich@2`, on a different axis: there, a prompt asked for
    facts nothing verifies; here, a prompt described its own input and got the
    description back as output.
    """
    flowed_prompt = flowed(REPORT_SYSTEM_PROMPT)
    assert "write about the portfolio, never about the report" in flowed_prompt
    assert "do not restate these instructions" in flowed_prompt
    assert "name two or three holdings, not all of them" in flowed_prompt
