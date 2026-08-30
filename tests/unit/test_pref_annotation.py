"""The `[pref:...]` grammar, and the two ways it touches the number checks.

Block 07 section 3.2. Two things are being asserted and they are worth naming
apart, because only the first looks like a parser test.

**The grammar.** Every failure is a token, nothing raises, and the caller is a
turn that has already answered -- so a marker this module cannot read must cost
the reader nothing at all.

**The interference.** A marker `numeric_verify` does not recognise is left in the
prose for a reader to see, and the digits inside its quote are extracted as the
model's own claims and checked against the transcript. That is the defect this
unit's first change exists to prevent, and it is invisible unless it is asserted:
the symptom is a correct answer reported as a fabrication.
"""

from __future__ import annotations

import pytest

from app.domain import pref_annotation as pa
from app.domain.numeric_verify import ToolReceipt, split_annotations, verify
from app.services.chat import display_text

MARKER = '[pref:exclusions+="defense" | strength=stated | quote="no defense stocks"]'


def parse(body: str) -> pa.PrefProposal | pa.PrefRefusal:
    return pa.parse(body)


def refusal(body: str) -> str:
    parsed = pa.parse(body)
    assert isinstance(parsed, pa.PrefRefusal)
    return parsed.reason


# -- the grammar ------------------------------------------------------------------


def test_the_worked_example_from_the_prompt_parses():
    """The one in `CHAT_SYSTEM_PROMPT`, byte for byte. A model copying the example
    it was given must not be the thing that fails."""
    parsed = parse('exclusions+="defense" | strength=stated | quote="I don\'t want defense stocks"')

    assert isinstance(parsed, pa.PrefProposal)
    assert parsed.key == "exclusions"
    assert parsed.op == pa.APPEND
    assert parsed.operand == "defense"
    assert parsed.strength == "stated"
    assert parsed.quote == "I don't want defense stocks"


def test_a_bare_operand_parses_because_a_real_model_wrote_one():
    """Found by running it, not by reading the grammar. A live turn produced
    `risk_tolerance=conservative` -- one bare word, no quotes -- and the first version
    of this parser refused it, logged `unparseable`, and lost the preference without
    telling anybody. Quoting a single token carries no meaning this code acts on.

    The key moved to `horizon` when `risk_tolerance` became a number: the recorded
    marker is now `invalid_value` on its operand and would pass this test for the wrong
    reason. The grammar being asserted is the bare operand, which has no key of its own.
    """
    parsed = parse(
        'horizon=short_term | strength=stated '
        '| quote="I would describe myself as a short-term investor."'
    )

    assert isinstance(parsed, pa.PrefProposal)
    assert parsed.operand == "short_term"
    assert parsed.quote == "I would describe myself as a short-term investor."


def test_a_bare_operand_is_trimmed_and_stops_at_the_separator():
    """The forgiving branch must not become a greedy one: an unquoted operand ends at
    the `|`, or `strength=stated` would be read as part of the value and every such
    marker would be an `invalid_value` instead."""
    parsed = parse('exclusions+= coal | strength=inferred | quote="no coal for me"')

    assert isinstance(parsed, pa.PrefProposal)
    assert parsed.operand == "coal"


def test_the_quote_delimiters_are_not_optional():
    """Strictness where it carries meaning. A quote holds spaces and punctuation, and
    its delimiters are the only thing that says where it ends -- so an unquoted one is
    unreadable rather than forgiving."""
    assert refusal("goals=x | strength=stated | quote=I want to retire") == "unparseable"


def test_a_scalar_key_is_set_rather_than_appended():
    parsed = parse('report_focus="risk" | strength=inferred | quote="I hate losses"')

    assert isinstance(parsed, pa.PrefProposal)
    assert parsed.op == pa.SET
    assert pa.merge(parsed, current="performance") == "risk"


def test_a_number_the_user_never_wrote_is_refused_though_the_quote_is_real():
    """The channel a numeric preference opens, and the defence that closes it.

    The evidence rule makes the *quote* verifiable -- it has to be verbatim in a `user`
    message or nothing is written. Nothing tied the **operand** to it, and with three
    allowed words that barely mattered: a wrong one was one of two other words. A
    percent has a hundred, so a genuine sentence beside an invented number is a
    fabricated figure carrying a receipt that checks out.

    Four directions, because three of them pass a weaker rule. `str(value) in quote`
    admits the 2 of "25%" and the 25 of "250"; a rule that only looked at the quote's
    existence admits the arithmetic case, which is the model computing a number.
    """
    real = 'risk_tolerance=25 | strength=stated | quote="I can stomach a 25% drawdown"'
    assert isinstance(parse(real), pa.PrefProposal)

    invented = 'risk_tolerance=60 | strength=stated | quote="I can stomach a 25% drawdown"'
    assert parse(invented) == pa.PrefRefusal("value_not_quoted")

    borrowed_digit = 'risk_tolerance=2 | strength=stated | quote="I can stomach a 25% drawdown"'
    assert parse(borrowed_digit) == pa.PrefRefusal("value_not_quoted")

    computed = 'risk_tolerance=25 | strength=stated | quote="I can stomach a quarter of it"'
    assert parse(computed) == pa.PrefRefusal("value_not_quoted")


def test_the_retired_vocabulary_is_refused_by_value_and_not_by_key():
    """`risk_tolerance` is still a key a model may propose; `conservative` is no longer a
    value it may hold. The two refusals are different tokens on purpose -- `unknown_key`
    would say this build has no such preference, which is false and would send anyone
    reading the log to the wrong place."""
    retired = 'risk_tolerance=conservative | strength=stated | quote="I am conservative"'
    assert parse(retired) == pa.PrefRefusal("invalid_value")


def test_whitespace_around_the_separators_is_not_a_grammar():
    """A model will write it both ways and neither spelling means anything
    different. Refusing one of them would be a repair loop over a space."""
    tight = parse('goals="retire at 60"|strength=stated|quote="I want to retire at 60"')
    loose = parse('goals="retire at 60"  |  strength=stated  |  quote="I want to retire at 60"')

    assert isinstance(tight, pa.PrefProposal)
    assert isinstance(loose, pa.PrefProposal)
    assert tight == loose


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("exclusions defense stated", "unparseable"),
        ('exclusions+="defense" | quote="no defense stocks"', "unparseable"),
        ('holdings+="AAPL" | strength=stated | quote="I hold AAPL"', "unknown_key"),
        ('risk_tolerance+="high" | strength=stated | quote="I take risk"', "bad_operator"),
        ('exclusions="defense" | strength=stated | quote="no defense stocks"', "bad_operator"),
        ('exclusions+="defense" | strength=certain | quote="no defense"', "bad_strength"),
        ('risk_tolerance="reckless" | strength=stated | quote="I take risk"', "invalid_value"),
        ('exclusions+="defense" | strength=stated | quote="   "', "quote_empty"),
        (
            'exclusions+="defense" | strength=stated | quote="' + "x" * 201 + '"',
            "quote_too_long",
        ),
    ],
)
def test_every_refusal_is_a_token(body: str, reason: str):
    assert refusal(body) == reason


def test_refusing_to_read_exclusions_as_a_replacement_is_the_point():
    """`exclusions="defense"` is the one refusal that costs something: it is a
    marker a model may well write, and the grammar could read it as "replace the
    list". It does not, because the reading that deletes four exclusions to store
    one is the worst available and no card would show the difference."""
    assert refusal('exclusions="defense" | strength=stated | quote="no defense"') == "bad_operator"


def test_the_operand_is_normalised_the_way_a_form_submission_is():
    """`normalise` is in `domain/` so that a proposal and a form write are
    comparable. Two channels that trimmed differently would make agreement between
    them undetectable, and `no_change` is decided by exactly that comparison."""
    parsed = parse('exclusions+="  Defense  " | strength=stated | quote="no defense stocks"')

    assert isinstance(parsed, pa.PrefProposal)
    assert pa.merge(parsed, current=["tobacco"]) == ["tobacco", "Defense"]
    # Case-insensitive de-duplication, from `normalise`: the merged value is what
    # is already stored, which is what `store.propose` answers `no_change` to.
    assert pa.merge(parsed, current=["defense"]) == ["defense"]


def test_merge_against_a_full_list_raises_rather_than_truncating():
    """Reachable only against stored data, which is why `parse` cannot decide it: a
    twenty-first exclusion is invalid only in the presence of the twenty before it."""
    parsed = parse('exclusions+="defense" | strength=stated | quote="no defense stocks"')
    assert isinstance(parsed, pa.PrefProposal)

    with pytest.raises(Exception, match="limited to"):
        pa.merge(parsed, current=[f"sector-{n}" for n in range(20)])


# -- the interference with the number checks --------------------------------------


def test_the_marker_is_stripped_from_what_a_reader_sees():
    """One stripper, and it is the verifier's own. A second definition of the marker
    vocabulary in the frontend is the thing `services/chat` refuses outright."""
    assert display_text(f"Noted.{MARKER}") == "Noted."


def test_the_marker_carries_its_body_out_intact():
    _, annotations = split_annotations(f"Noted. {MARKER}")
    markers = [a for a in annotations if a.kind == "pref"]

    assert len(markers) == 1
    assert isinstance(pa.parse(markers[0].payload), pa.PrefProposal)


def test_digits_inside_a_quote_are_not_read_as_the_models_claims():
    """The defect this change prevents, stated as a test rather than as a comment.
    Before the marker was in the grammar it survived into the cleaned text, and
    `20` out of the user's own sentence was checked against the transcript and
    reported as a fabricated figure -- a correct answer, failed."""
    receipts = [ToolReceipt(seq=1, name="get_quote", result={"quotes": []})]
    text = (
        "Understood.\n"
        '[pref:goals="cap tech at 20 percent" | strength=stated '
        '| quote="I never want more than 20 percent in tech"]'
    )

    result = verify(text, receipts)

    assert result.passed, result.findings
    assert result.numbers_checked == 0


def test_a_preference_marker_does_not_make_a_number_look_sourced():
    """`numbers_annotated` feeds L2 and L3. A marker bound to whatever number it
    happens to follow would score an unsourced figure as sourced, which is the
    quiet direction of that failure."""
    receipts = [ToolReceipt(seq=1, name="get_quote", result={"quotes": []})]
    text = f'Your book is up 4.5% this week. {MARKER}'

    result = verify(text, receipts)

    assert result.numbers_checked == 1
    assert result.numbers_annotated == 0
    assert not result.passed
