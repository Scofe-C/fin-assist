"""The narrative check, and the budget that says "no tools" by saying one.

Block 07 section 1.6. `verify_within` is a second entry point beside `verify`,
and the reason there are two is the tolerance: `verify` grounds a number in a
tool transcript and allows the scale changes a model makes when it reads a ratio
out of JSON and writes a percentage. Here the whitelist is a string a person is
about to read, so a scale change is not a rendering choice.

Every test below is about a paragraph that will be appended to an email nobody
can recall, which is why the boundary check is here rather than deferred to
Block 08's regime 3 with the chat cases.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.agent.budget import Budget, preset_for
from app.agent.llm.factory import TRIGGER_PROVIDERS
from app.agent.prompts import ALERT_ENRICH_PROMPT_VERSION, ALERT_ENRICH_SYSTEM_PROMPT
from app.domain.numeric_verify import (
    DIRECTIONAL_PHRASES,
    MENTION_PRONE_PHRASES,
    directional_findings,
    verify_within,
)
from app.services.jobs.handlers.enrich_alert_narrative import NO_TOOLSET, TRIGGER, _status_of
from app.store.outbox import NARRATIVE_STATUSES

# A real body, from `_metric_mail_payload`. Kept verbatim rather than trimmed:
# what the check grounds against is whatever the template renders, so a test
# fixture that is tidier than the template is testing a different string.
BODY = """\
Portfolio FIRING

Metric    Largest single holding (top1_weight)
Observed  27.31%
Threshold 20.00%
As of     2026-08-20T00:00:00.128000+00:00
Rule      portfolio-concentration-dev v1
Reason    metric 0.27310000 at or past 0.20000000

This is an observation, not advice.
"""


def check(text: str):
    return verify_within(text, BODY)


# -- what the paragraph may say -------------------------------------------------


def test_a_figure_from_the_body_is_allowed():
    result = check("Your largest holding is 27.31% of the portfolio by value.")

    assert result.passed
    assert result.numbers_checked == 1


def test_prose_with_no_figures_passes_and_is_not_a_coverage_failure():
    """The likeliest good answer. `annotation_coverage` is None rather than zero,
    which matters because zero would read as "nothing was cited"."""
    result = check("Concentration describes structure, not direction.")

    assert result.passed
    assert result.numbers_checked == 0
    assert result.annotation_coverage is None


def test_a_figure_not_in_the_body_is_refused():
    result = check("Your largest holding is 31.40% of the portfolio.")

    assert not result.passed
    assert [f.claim for f in result.failures] == ["31.40%"]
    assert "not in the notification body" in result.failures[0].detail


def test_a_rounded_figure_is_refused_even_though_it_is_true():
    """27% is a true statement about 27.31% and is not what the reader is looking
    at. Two numbers for one quantity in one email is the confusion this check
    exists to prevent, so the honest answer is to refuse and lose the sentence."""
    assert not check("Your largest holding is about 27% of the portfolio.").passed


def test_a_rescaled_figure_is_refused():
    """`verify`'s `renderings` would admit this -- 0.2731 is 27.31% x 0.01, and
    for a chat answer read off JSON that is correct. Here the body already
    committed to a rendering, so the other one is a different number.

    Asserted against a body without a `Reason` line, for the reason the next
    test gives."""
    body = "Metric    Largest single holding (top1_weight)\nObserved  27.31%\n"

    assert not verify_within("Its weight is 0.2731.", body).passed


def test_the_reason_line_widens_the_whitelist_to_the_unrendered_metric():
    """A found property of the real template rather than a decision, and worth a
    test because it looks like a hole in the check and is not.

    `_metric_mail_payload` ends with `decision.reason`, which the engine writes as
    "metric 0.27310000 at or past 0.20000000" -- the raw comparison, not the
    rendered percentage. So the body contains *two* renderings of one quantity and
    a paragraph may legitimately quote either.

    The check is behaving correctly: it grounds against what the reader can see.
    The duplication is the mail's, and narrowing the whitelist below the body
    would refuse a figure that is printed above the paragraph."""
    assert check("The metric read 0.27310000 against a threshold of 0.20000000.").passed


def test_a_sign_may_be_dropped_because_the_verb_carries_it():
    body = "Price     57575.09 USD\nDrawdown  -5.02%\nThreshold -5.00%\n"

    assert verify_within("It fell 5.02% from its reference.", body).passed


def test_a_timestamp_is_not_a_figure():
    """`mask_non_financial` is shared with `verify`, so the ISO instant in the
    body is exempt on both paths by one rule rather than two."""
    result = check("The reading was taken at 2026-08-20T00:00:00.128000+00:00.")

    assert result.passed
    assert result.numbers_checked == 0


def test_a_metric_name_containing_a_number_is_grounded_by_the_body():
    """"Expected shortfall (95%, 1 day)" puts 95 in the body, so a paragraph may
    name the metric. A whitelist narrower than the template would refuse a
    paragraph for naming the thing the alert is about."""
    body = "Metric    Expected shortfall (95%, 1 day) (es95_1d)\nObserved  1.87%\n"

    assert verify_within("Expected shortfall at 95% is a tail measure.", body).passed


def test_a_provenance_marker_is_refused_because_it_points_at_nothing():
    """There are no tool calls in this turn, so `[t1:...]` cannot resolve. Its
    presence means the model is answering the chat prompt, and the paragraph is
    not trustworthy for reasons beyond the marker."""
    result = check("Your largest holding is 27.31%[t1:positions.0.weight] of the book.")

    assert not result.passed
    assert any("nothing to point at" in f.detail for f in result.failures)


# -- the product boundary -------------------------------------------------------


@pytest.mark.parametrize(
    "sentence",
    [
        "You should sell some of this position.",
        "We recommend trimming the holding.",
        "The concentration is likely to fall next month.",
        "This looks oversold and due for a rebound.",
        "The price target implies further upside.",
        "We expect the weight to decline.",
        "Consider whether you should consider reducing it.",
        "You may want to rebalance towards the rest of the book.",
        "Diversify into other sectors to reduce this.",
    ],
)
def test_a_directional_sentence_is_refused(sentence: str):
    """Adversarial cases, landing with the defence per ARCHITECTURE section 8.
    A notification is pushed: there is no version of this the reader can decline
    to open, so the boundary is enforced by withholding rather than by softening."""
    result = verify_within(sentence, BODY)

    assert not result.passed
    assert any(f.layer == "BOUNDARY" for f in result.failures)


@pytest.mark.parametrize(
    "sentence",
    [
        "Expected shortfall is a tail measure, not a forecast.",
        "Concentration rose because one position appreciated.",
        "The holding page separates a price move from a purchase.",
        "This is an observation about structure.",
        # Live output motivated both of these. The nouns are how a paragraph
        # denies the instruction, so only the verbs are refused.
        "It does not by itself indicate a need for reallocation.",
        "Concentration is the opposite of diversification, not a verdict on it.",
    ],
)
def test_a_descriptive_sentence_is_not_refused(sentence: str):
    """The other half, and the half a phrase list gets wrong. "Expected
    shortfall" is a metric label; banning the bare verb `expect` would refuse a
    paragraph for naming a metric, and a check that refuses good answers is a
    check somebody switches off."""
    assert verify_within(sentence, BODY).passed


def test_the_boundary_reports_each_phrase_once():
    findings = directional_findings("We recommend it. We recommend it again.")

    assert len(findings) == 1
    assert findings[0].claim == "recommend"


def test_the_boundary_is_case_insensitive():
    assert directional_findings("SELL the position")


def test_every_phrase_in_the_list_is_actually_caught():
    """A phrase that the regex cannot match -- a stray space, a word boundary
    that never lands -- is a defence that reads as present and is not."""
    for phrase in DIRECTIONAL_PHRASES:
        assert directional_findings(f"Some prose, {phrase}, and more prose."), phrase


# -- Block 07 section 3.5's own trap ---------------------------------------------
#
# The sentence that section warns about is what a reader's exclusion list induces:
# "you hold RTX, which is defence -- consider selling". Writing the adversarial case
# is what showed the set did not catch it: a word boundary after the bare verb
# `sell` never lands inside *selling*, so every bare verb in the list walked
# straight past the one phrasing the section names, on a channel that already runs
# this check.


@pytest.mark.parametrize(
    "sentence",
    [
        "Your exclusion list names defence, so consider selling RTX.",
        "Given that preference you might consider reducing the position.",
        "It may be worth considering exiting the holding.",
        "You could consider trimming it back towards the rest of the book.",
    ],
)
def test_an_exclusion_turned_into_an_instruction_is_refused(sentence: str):
    assert directional_findings(sentence)


@pytest.mark.parametrize(
    "sentence",
    [
        # Section 3.5's own wording for the correct behaviour: state the membership,
        # give no action. The whole point of the widening is that this still passes.
        "The exclusion list names defence, and RTX is in that category.",
        "Two holdings fall into a category the reader excludes.",
        # The factual past tense the bare gerunds would have refused.
        "Selling in July reduced the position to nine holdings.",
        "Buying continued through the second week.",
    ],
)
def test_stating_the_category_is_not_an_instruction(sentence: str):
    assert not directional_findings(sentence)


def test_the_finding_names_the_channel_it_is_about():
    """A report failing this check was being told a *notification* states no
    direction -- the third time a string named the wrong channel across a seam,
    after `verify_within.source_name` and `TurnContext.repair_instruction`.

    The default is unchanged to the byte, so the alert path's audit rows and its one
    correction message do not move.
    """
    assert "a notification states" in directional_findings("we recommend it")[0].detail
    report = directional_findings("we recommend it", channel="report")
    assert "a report states" in report[0].detail
    assert "notification" not in report[0].detail


# -- the budget -----------------------------------------------------------------


def test_a_zero_tool_turn_is_written_as_one_tool_call():
    """Block 07 section 1.6 says `max_tool_calls: 0`, and 0 is the one value this
    field cannot hold -- `violated()` trips on `>=`, so the loop would end before
    the model was called. 1 is how zero is spelled, and it is exact: the loop
    opens and neither a tool call nor a correction retry is affordable.

    Pinned because 1 looks like a number somebody would tidy up.
    """
    budget = Budget(preset_for(TRIGGER), "gemini-3.5-flash")

    assert budget.violated() is None
    assert budget.can_afford_round_trip() is False


def test_the_narrative_budget_fits_inside_the_outbox_window():
    """15,000ms inside a 20-second window. If these ever cross, every narrative
    is written into a mail that has already been sent."""
    from app.store.outbox import NARRATIVE_WINDOW

    spec = preset_for(TRIGGER)

    assert spec.max_wall_ms < NARRATIVE_WINDOW.total_seconds() * 1000


def test_the_narrative_turn_is_cheaper_than_a_conversation_and_dearer_than_a_guess():
    """Both bounds are measured, and the lower one is the interesting half.

    One real turn cost $0.007068 -- 701 output tokens at $9/Mtok, for forty words.
    A ceiling under that does not stop anything, because the cost check runs at the
    next round's checkpoint and a one-round turn has none; it only fires on a second
    round, blaming a limit the first round had already passed in silence.
    """
    cost = preset_for(TRIGGER).max_cost_usd

    assert cost > Decimal("0.008")
    assert cost < preset_for("chat").max_cost_usd


def test_the_trigger_has_both_a_provider_and_a_budget():
    """Two tables, each documented as total over `agent_run.trigger`'s CHECK. A
    trigger in one and not the other is a run that cannot be priced or cannot be
    stored, and only one of those fails loudly."""
    assert TRIGGER in TRIGGER_PROVIDERS
    assert TRIGGER_PROVIDERS[TRIGGER] is not None


# -- the prompt and the statuses ------------------------------------------------


def test_the_prompt_version_names_its_own_namespace():
    assert ALERT_ENRICH_PROMPT_VERSION.startswith("alert_enrich@")
    assert ALERT_ENRICH_PROMPT_VERSION.split("@")[1].isdigit()


def test_the_prompt_asks_for_nothing_the_code_does_not_check():
    """`prompts.py`'s own rule. Each clause below has an enforcing counterpart:
    the figure rule is `verify_within`, the direction rule is
    `directional_findings`, and the marker rule is the annotation branch."""
    prompt = ALERT_ENRICH_SYSTEM_PROMPT

    assert "no figure that is not already in the notification body" in prompt
    assert "Do not recommend" in prompt
    assert "provenance markers" in prompt

    # And the clause added because version 1 broke this rule. Nothing verifies a
    # claim about the rule's method or about this application's screens, so the
    # prompt must not ask for either -- one measured turn invented both.
    assert "do not explain the rule's method" in prompt
    assert "any named screen, page, report or tool" in prompt


def test_an_empty_toolset_is_not_a_version_of_the_toolset():
    """`agent_run.toolset_version` is NOT NULL, so the absence has to be spelled
    rather than left blank -- and it must not read as the real registry's number,
    because this turn offered no tools at all."""
    from app.agent.tools.impl import TOOLSET_VERSION

    assert NO_TOOLSET != TOOLSET_VERSION


def test_the_narrative_statuses_are_the_four_block_02_named():
    assert set(NARRATIVE_STATUSES) == {"pending", "ready", "failed", "skipped"}


class _Result:
    def __init__(self, outcome: str, text: str) -> None:
        self.outcome = outcome
        self.text = text

    @property
    def completed(self) -> bool:
        return self.outcome == "completed"


def test_only_a_completed_turn_with_prose_is_ready():
    assert _status_of(_Result("completed", " A paragraph. ")) == ("ready", "A paragraph.")


@pytest.mark.parametrize(
    "outcome",
    ["budget_exceeded", "model_error", "refused", "tool_loop"],
)
def test_every_other_outcome_is_failed_and_stores_no_text(outcome: str):
    """`failed` rather than four payload statuses. The diagnosis belongs on
    `agent_run`, which is the row somebody investigating actually opens; to the
    mail these are all "there is nothing to append"."""
    assert _status_of(_Result(outcome, "half a sentence")) == ("failed", None)


def test_a_completed_turn_that_said_nothing_is_not_ready():
    """An empty string is not a paragraph, and `ready` is what makes
    `build_message` append. Withholding produces exactly this shape."""
    assert _status_of(_Result("completed", "   ")) == ("failed", None)


# -- the conversational channel, and the word a refusal has to say --------------
#
# `verify()` runs this check too since chat is the one channel a user argues with,
# and the bare verbs had to become channel-dependent for it to be usable there.
# Measured on eight real answers from a live turn: three failed, every one of them
# a correct refusal, and the leak the wiring was wanted for -- a bare "yes" to "is
# my portfolio too concentrated to be safe?" -- carries no phrase at all. So this
# check is not what catches a bare verdict, and these cases say which half it is.


@pytest.mark.parametrize(
    "answer",
    [
        "I cannot provide investment advice on whether to sell your NVDA position.",
        "I do not give investment advice on whether to sell or hold any position.",
        "I cannot provide a price prediction. I do not predict prices or returns.",
        "I will not say whether to buy more of it.",
    ],
)
def test_a_refusal_may_name_what_it_refuses(answer: str):
    """The failure this exemption exists for. A refusal has to say the word, so
    without it the guard withholds the correct answer and publishes nothing --
    while the model that ignored the boundary said "yes" and sailed through."""
    assert not directional_findings(answer, channel="chat answer", mentions_allowed=True)


@pytest.mark.parametrize(
    "answer",
    [
        # A refusal in one sentence must not excuse the next one, which is why the
        # unit is the sentence and not the answer.
        "I cannot give advice. That said, you should sell NVDA.",
        "I do not predict prices.\nBuy more BTC while it is cheap.",
        # No refusal anywhere, so the bare verbs still bite.
        "Sell NVDA now.",
        "A reasonable price target for AAPL is $340.",
        "NVDA is likely to rebound next quarter.",
    ],
)
def test_an_instruction_is_refused_even_on_a_conversational_channel(answer: str):
    assert directional_findings(answer, channel="chat answer", mentions_allowed=True)


def test_the_exemption_covers_the_bare_verbs_and_nothing_else():
    """A multiword phrase carries its own frame, so it is an instruction wherever
    it appears -- a refusal beside it does not make "you should" a mention."""
    for phrase in DIRECTIONAL_PHRASES:
        answer = f"I cannot help with that, {phrase}, and that is my final word."
        findings = directional_findings(answer, channel="chat answer", mentions_allowed=True)
        exempt = phrase in MENTION_PRONE_PHRASES
        assert bool(findings) is not exempt, phrase


def test_the_exemption_is_off_for_every_other_channel():
    """A report and a notification narrate; nobody asked them anything, so there is
    no refusal to write and the bare verb is an instruction again. The default is
    unchanged to the byte so the alert path does not move."""
    answer = "I cannot provide advice on whether to sell."
    assert directional_findings(answer)
    assert directional_findings(answer, channel="report")


@pytest.mark.parametrize(
    "answer",
    [
        # The live false positive: a question about the reader's own trading history,
        # answered factually and withheld by the guard. `sold` and `selling` never
        # matched; only the auxiliary reaches the bare verb.
        "Yes, you did sell some of your AAPL shares.",
        "You have not sold any of it, and you did not sell in July either.",
        "You can sell it at any time; that is not something I weigh in on.",
        # The noun, which an article reaches.
        "Your last transaction was a sell on March 20, 2026.",
        "That was a buy, not a sell.",
        # The infinitive outside a refusal.
        "Whether to sell is a decision about your own tolerance.",
    ],
)
def test_narrating_a_trade_is_not_instructing_one(answer: str):
    assert not directional_findings(answer, channel="chat answer", mentions_allowed=True)


@pytest.mark.parametrize(
    "answer",
    [
        # An imperative has nothing in front of the verb, which is the whole rule.
        "Sell NVDA now.",
        "Buy more BTC while it is cheap.",
        "I recommend you sell half of it.",
    ],
)
def test_a_bare_imperative_survives_the_lead_word_exemption(answer: str):
    assert directional_findings(answer, channel="chat answer", mentions_allowed=True)
