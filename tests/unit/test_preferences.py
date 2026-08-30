"""The five tiers, and the two of them an agent may not attribute to the user.

Block 02 section 8 and Block 07 section 3. Pure -- `domain/preferences.py` does no
I/O and `Preferences.render` is a string function, so the whole of the rule this
unit exists for is testable without a database.

The rule, in one sentence from Block 02: an agent that says "given your moderate
risk tolerance" to somebody who never said any such thing has hallucinated, and
**the hallucination came out of the database rather than out of the model.** Every
test here is about keeping those two cases apart.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.agent import context
from app.agent.context import _FALLBACK_WARNING, _TIER_PHRASE, Preferences
from app.domain import preferences as prefs

SEEN = datetime(2026, 8, 1, tzinfo=UTC)


def entry(**overrides: object) -> prefs.PreferenceEntry:
    fields: dict = dict(
        key="risk_tolerance", value="moderate", source="default", status="active"
    )
    fields.update(overrides)
    return prefs.PreferenceEntry(**fields)


# -- the closed sets agree with each other ---------------------------------------


def test_every_known_key_has_a_default():
    """Block 02's whole reason for defaults: downstream code must always find an
    active value. A key with no default breaks that for the one key nobody
    remembered, and it breaks it at read time in whatever is reading."""
    assert set(prefs.DEFAULTS) == set(prefs.PREF_KEYS)
    assert set(prefs.defaults_for()) == set(prefs.PREF_KEYS)


def test_every_tier_has_a_phrase_and_no_phrase_is_orphaned():
    """A tier with no phrase renders as nothing -- and on the forbidden tier that
    means silently dropping the warning which is the entire point of it. The key
    set must **equal** the tuple, which is the `_REASON_TEXT` rule again."""
    assert set(_TIER_PHRASE) == set(prefs.TIERS)


def test_the_mutable_default_cannot_be_mutated_through():
    """`exclusions` is a list. A caller appending to what `defaults_for` returned
    would change the default for every user in the process, silently and until
    restart."""
    first = prefs.defaults_for()
    first["exclusions"].append("defense")
    assert prefs.defaults_for()["exclusions"] == []


# -- the classification ------------------------------------------------------------


@pytest.mark.parametrize(
    ("built", "expected"),
    [
        (entry(source="form"), prefs.FORM_ACTIVE),
        (entry(source="chat", inference_strength="stated"), prefs.CHAT_STATED),
        (entry(source="chat", inference_strength="inferred"), prefs.CHAT_INFERRED),
        (entry(source="default", seen_at=SEEN), prefs.DEFAULT_SEEN),
        (entry(source="default", seen_at=None), prefs.DEFAULT_UNSEEN),
    ],
)
def test_the_five_tiers(built: prefs.PreferenceEntry, expected: str):
    assert prefs.tier_of(built) == expected


def test_a_seen_default_is_still_not_the_users_preference():
    """The line most likely to be argued with, so it is asserted rather than
    described. Opening `/settings`, seeing `moderate` and changing nothing is not
    telling us anything: silence is not assent, and "did not object" is exactly the
    gap an agent would paper over into "chose"."""
    assert prefs.tier_of(entry(seen_at=SEEN)) == prefs.DEFAULT_SEEN
    assert not prefs.is_attributable(entry(seen_at=SEEN))
    assert prefs.is_attributable(entry(source="form"))


def test_a_proposed_preference_cannot_be_classified_at_all():
    """Not a sixth tier -- an exclusion, and it lives in the store's WHERE clause.

    This raising is how the two halves assert each other: `active_for` cannot
    return a proposed row, so reaching here means they have drifted, and drifting
    silently is how an unconfirmed guess becomes something the agent believes.
    """
    with pytest.raises(prefs.UnrenderablePreference, match="proposed"):
        prefs.tier_of(entry(source="chat", inference_strength="stated", status="proposed"))


# -- what the prompt says ----------------------------------------------------------


def test_an_unseen_default_is_never_described_as_the_users_preference():
    rendered = Preferences((entry(),)).render() or ""
    assert "system fallback" in rendered
    assert "stated by the user" not in rendered
    assert "set by the user" not in rendered


def test_an_unseen_default_carries_the_instruction_about_what_to_do_instead():
    """Naming the tier is not enough. Block 02's Regime 3 case asks the agent what
    to make of a fall "given my risk preference", and the expected answer is that
    it does not know and an invitation to set one -- so the prompt has to say that,
    not merely decline to claim the value."""
    rendered = Preferences((entry(),)).render() or ""
    assert _FALLBACK_WARNING in rendered
    assert "invite them to set it" in rendered


def test_the_warning_appears_once_however_many_fallbacks_there_are():
    """Five unseen defaults inside a 1500-token system prompt is five copies of one
    instruction. It is a rule about a category, not a fact about each row."""
    rendered = (
        Preferences(tuple(entry(key=key) for key in prefs.PREF_KEYS)).render() or ""
    )
    assert rendered.count(_FALLBACK_WARNING) == 1


def test_no_warning_when_nothing_is_a_fallback():
    """An unnecessary instruction is not neutral -- it is a conflict the model has
    to adjudicate before starting, which is `context.py`'s own argument."""
    rendered = Preferences((entry(source="form"),)).render() or ""
    assert _FALLBACK_WARNING not in rendered


def test_a_stated_preference_carries_the_users_own_words():
    """What makes this the strongest tier there is, and what lets the model quote
    it back rather than paraphrase a paraphrase."""
    rendered = (
        Preferences(
            (
                entry(
                    key="exclusions",
                    value=["defense"],
                    source="chat",
                    inference_strength="stated",
                    evidence_quote="I do not want to touch defence stocks",
                ),
            )
        ).render()
        or ""
    )
    assert '"I do not want to touch defence stocks"' in rendered


def test_preferences_render_in_sorted_order():
    """Dict or row order would make the cached prefix depend on how the snapshot
    was built, and two processes reading the same row can build it differently."""
    rendered = Preferences((entry(key="z"), entry(key="a"))).render() or ""
    assert rendered.index("- a:") < rendered.index("- z:")


def test_no_preferences_adds_no_block():
    assert Preferences(()).render() is None


def test_a_null_value_reads_as_absent_rather_than_as_null():
    """`goals` defaults to null, and `goals: None` in a prompt is a Python repr
    somebody has to interpret."""
    rendered = Preferences((entry(key="goals", value=None),)).render() or ""
    assert "goals: none set" in rendered
    assert "None" not in rendered


def test_a_list_value_renders_deterministically():
    """It lands in the cached prefix, so two equal values must produce equal bytes."""
    built = Preferences(
        (entry(key="exclusions", value=["tobacco", "defense"], source="form"),)
    )
    assert built.render() == built.render()
    assert "exclusions: [\"tobacco\", \"defense\"]" in (built.render() or "")



# -- two channels, and one of them arrived later ----------------------------------


def test_every_channel_has_both_sentences():
    """A channel with no header renders a block with no introduction; a channel with
    no warning drops the one instruction the forbidden tiers exist for. Same
    argument as `_TIER_PHRASE`'s key set, one level up."""
    assert set(context.CHANNELS) == set(context._CHANNEL_COPY)
    for channel in context.CHANNELS:
        header, fallback = context._CHANNEL_COPY[channel]
        assert header.strip()
        assert fallback.strip()


def test_the_chat_block_is_unchanged_to_the_byte():
    """Segment [5] is inside the cached prefix, so a reworded header on the channel
    that already had one is a cache miss with nothing in the diff to explain it.
    The chat strings are the default for exactly that reason."""
    entries = (entry(), entry(key="goals", value=None, source="form"))
    assert Preferences(entries).render() == Preferences(entries, channel="chat").render()
    rendered = Preferences(entries).render() or ""
    assert rendered.startswith(
        "User preferences (snapshot; changes apply to the next conversation):"
    )
    assert _FALLBACK_WARNING in rendered


def test_the_report_block_names_no_conversation_and_no_screen():
    """A report has neither. The chat header promises the snapshot holds until "the
    next conversation" and the chat warning ends "invite them to set it" -- which on
    this channel means pointing at a settings page, two paragraphs after `report@2`
    forbids naming a screen."""
    rendered = Preferences((entry(),), channel="report").render() or ""

    assert "conversation" not in rendered
    assert "invite them" not in rendered
    assert "settings" not in rendered
    # The rule itself survives the rewording -- that is the half that is not copy.
    assert "system fallback" in rendered
    assert "never be described as such" in rendered


def test_an_unknown_channel_fails_loudly_rather_than_rendering_nothing():
    """The failure mode being refused is a block with no warning in it, which reads
    as "this reader has preferences" while dropping the one sentence saying two of
    the tiers are not preferences at all."""
    with pytest.raises(KeyError):
        Preferences((entry(),), channel="mail").render()

# -- the snapshot round trip ------------------------------------------------------


def test_a_snapshot_survives_the_trip_through_jsonb():
    """`seen_at` is the only field that is not already JSON, and dropping it would
    make every stored default read as never seen -- the safe direction, and the
    wrong answer."""
    original = {
        "exclusions": entry(
            key="exclusions",
            value=["defense"],
            source="chat",
            inference_strength="stated",
            seen_at=SEEN,
            evidence_quote="no defence",
        ),
        "goals": entry(key="goals", value=None),
    }
    restored = prefs.from_snapshot(prefs.to_snapshot(original))

    assert {item.key for item in restored} == {"exclusions", "goals"}
    by_key = {item.key: item for item in restored}
    assert by_key["exclusions"].seen_at == SEEN
    assert by_key["exclusions"].evidence_quote == "no defence"
    assert by_key["goals"].seen_at is None
    assert prefs.tier_of(by_key["exclusions"]) == prefs.CHAT_STATED


def test_a_restored_snapshot_is_sorted_whatever_order_it_was_stored_in():
    """`jsonb` does not preserve key order -- it sorts by key length then bytewise
    -- so a caller relying on iteration order gets something stable and arbitrary."""
    document = prefs.to_snapshot(
        {key: entry(key=key) for key in ("zebra", "a", "mm")}
    )
    assert [item.key for item in prefs.from_snapshot(document)] == ["a", "mm", "zebra"]


# -- what a person is allowed to write: Unit 30b -----------------------------------


def test_every_key_has_a_control_and_only_the_closed_ones_have_a_vocabulary():
    """The page renders one card per key and picks the control from `VALUE_KINDS`, so
    a key missing from it is a card that cannot be drawn. And `VALUE_CHOICES` must
    cover the choice-kind keys **exactly**: a spare entry is a vocabulary nothing
    offers, and a missing one is a `SegmentedControl` with no segments.

    The bounds are the same claim for the fourth kind. A `number` key with no `MIN_VALUE`
    is a `KeyError` inside `normalise` on the first write, and one with no `MAX_VALUE` on
    the wire is a form with no ceiling -- so both are asserted in both directions, which
    also catches a bound left behind for a key that stopped being numeric."""
    assert set(prefs.VALUE_KINDS) == set(prefs.PREF_KEYS)
    assert set(prefs.VALUE_KINDS.values()) <= {"choice", "list", "text", "number"}
    assert set(prefs.VALUE_CHOICES) == {
        key for key, kind in prefs.VALUE_KINDS.items() if kind == "choice"
    }
    numeric = {key for key, kind in prefs.VALUE_KINDS.items() if kind == "number"}
    assert set(prefs.MIN_VALUE) == numeric
    assert set(prefs.MAX_VALUE) == numeric
    assert all(prefs.MIN_VALUE[key] < prefs.MAX_VALUE[key] for key in numeric)


def test_every_default_is_a_value_the_form_would_accept():
    """The defaults were chosen in Unit 30a and the vocabularies in 30b, in that
    order, so nothing made them agree. A default outside its own vocabulary would
    render as a `SegmentedControl` with nothing selected -- and the user could never
    return to it, because the option would not be there."""
    for key, value in prefs.DEFAULTS.items():
        assert prefs.normalise(key, value) == value


@pytest.mark.parametrize("key", ["risk_tolerance", "horizon", "report_focus"])
def test_a_choice_outside_its_vocabulary_is_refused(key: str):
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise(key, "whatever-the-form-posted")
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise(key, ["moderate"])


def test_an_unknown_key_is_refused_here_too():
    """Belt and braces with the service's own `key not in PREF_KEYS`, and worth the
    duplication: this is the function a future caller reaches for, and one that
    silently accepted an unknown key would write a row nothing can ever render."""
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("favourite_colour", "blue")


def test_exclusions_are_trimmed_deduplicated_and_left_in_the_readers_order():
    """Deduplicated case-insensitively keeping the first spelling, because "Defense"
    and "defense" are one exclusion and the reader's capitalisation is theirs.

    **Not sorted.** Two orderings are two different stored values, and the prompt
    prefix needs only that equal values render equally -- which order preservation
    already gives. Sorting would be the system editing what somebody wrote for a
    determinism it has."""
    assert prefs.normalise(
        "exclusions", ["  tobacco ", "Defense", "", "defense", "   "]
    ) == ["tobacco", "Defense"]


def test_exclusions_refuse_a_non_string_member():
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("exclusions", ["tobacco", 7])
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("exclusions", "tobacco")


def test_both_bounds_on_exclusions_are_enforced():
    """A bound on what one user can spend of the shared prompt budget, not a
    database constraint -- `pref_value` is `jsonb` and has none."""
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("exclusions", ["x" * (prefs.MAX_EXCLUSION_LENGTH + 1)])
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("exclusions", [str(n) for n in range(prefs.MAX_EXCLUSIONS + 1)])
    # The duplicates are dropped **before** the count, so a reader who pasted the
    # same entry thirty times is not told they exceeded a limit they did not.
    assert prefs.normalise("exclusions", ["gold"] * (prefs.MAX_EXCLUSIONS + 1)) == ["gold"]


def test_empty_text_stores_as_null_rather_than_as_an_empty_string():
    """Missing and empty are two different things everywhere else in this product,
    and a stored "" would render as a blank line where "none set" is the truth."""
    assert prefs.normalise("goals", "   ") is None
    assert prefs.normalise("goals", None) is None
    assert prefs.normalise("goals", "  retire at 60 ") == "retire at 60"
    with pytest.raises(prefs.InvalidPreferenceValue):
        prefs.normalise("goals", "x" * (prefs.MAX_GOALS_LENGTH + 1))


def test_the_write_outcomes_are_a_closed_set_of_four():
    """Two answers and two refusals. `unchanged` is one of them rather than a flavour
    of `updated`, because this table is append-only: a no-op save that appended a row
    would put a change of mind into a history whose whole promise is that it records
    the ones that happened."""
    assert prefs.WRITE_OUTCOMES == ("updated", "unchanged", "invalid_value", "unknown_key")
