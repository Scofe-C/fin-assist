"""The declared wire shape and the serializer must be the same set of keys.

`test_portfolio_wire.py` makes the argument in full and it applies unchanged:
FastAPI validates a response against the declared type and **silently drops** keys
the type does not declare, so a missing declaration is a field that quietly stops
arriving while the endpoint keeps returning 200. The reverse -- a declared key the
serializer omits -- is a 500, which is loud and therefore the safer direction.

It is owed here for a reason particular to this resource. `_out` is a dict literal
rather than a dataclass's `as_json()`, so there is no field list anywhere that a
reader could compare it against by eye, and the one thing every key on it feeds is
the page whose whole purpose is displaying provenance. A dropped `tier` would leave
`/settings` rendering values with no statement about where they came from, which is
the page rendering the opposite of what it exists for.

Walked at depth: `PreferenceOut` is nested inside both `PreferencesOut` and
`PreferenceWriteOut`, and a top-level assertion would guard three keys and leave
nine unguarded.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import get_type_hints

from app.domain import preferences as prefs
from app.services.preferences import (
    PreferenceOut,
    PreferencesOut,
    PreferenceWriteOut,
    ProposalDecisionOut,
    ProposalOut,
    ProposalSeenOut,
    SeenOut,
    _out,
    _proposal_out,
)
from app.store.preferences import ProposalRow

SEEN = datetime(2026, 8, 1, tzinfo=UTC)


def entry(**overrides: object) -> prefs.PreferenceEntry:
    fields: dict = dict(
        key="risk_tolerance", value=20, source="default", status="active"
    )
    fields.update(overrides)
    return prefs.PreferenceEntry(**fields)


def test_one_preference_emits_exactly_its_declared_keys():
    emitted = _out(entry())
    assert set(emitted) == set(get_type_hints(PreferenceOut))
    # A number key has no length limit, and that is `None` rather than a large
    # number: "no limit" and "a limit of 10000" are different claims, and a form
    # would enforce the second one. Its own bounds travel instead, and they travel
    # because the form sets `min` and `max` from them rather than carrying a copy.
    assert emitted["max_length"] is None
    assert emitted["max_items"] is None
    assert (emitted["min_value"], emitted["max_value"]) == (
        prefs.MIN_VALUE["risk_tolerance"],
        prefs.MAX_VALUE["risk_tolerance"],
    )


def test_a_list_valued_preference_emits_the_same_keys_as_a_scalar_one():
    """The row most likely to be built by a second code path one day. `exclusions`
    is the only key whose value is a container and the only one whose `choices` is
    empty, so it is the shape where a serializer would be tempted to omit a field
    rather than send an empty one."""
    listed = _out(entry(key="exclusions", value=["defense"], source="form"))

    assert set(listed) == set(get_type_hints(PreferenceOut))
    assert listed["choices"] == []
    assert listed["kind"] == "list"
    # Both bounds, because this is the only key that has both -- and they are what
    # the form's `maxLength` is set from, so an omitted one is a field that stops
    # bounding anything.
    assert listed["max_length"] == prefs.MAX_EXCLUSION_LENGTH
    assert listed["max_items"] == prefs.MAX_EXCLUSIONS


def test_a_chat_sourced_preference_still_emits_every_key():
    """Nothing writes one until Unit 30d, which is exactly why it is asserted now:
    the fields only a chat-sourced row populates are the ones a serializer written
    against default rows would forget."""
    quoted = _out(
        entry(
            key="exclusions",
            value=["defense"],
            source="chat",
            inference_strength="stated",
            seen_at=SEEN,
            evidence_quote="I do not want to touch defence stocks",
        )
    )

    assert set(quoted) == set(get_type_hints(PreferenceOut))
    assert quoted["tier"] == prefs.CHAT_STATED
    assert quoted["evidence_quote"] == "I do not want to touch defence stocks"
    assert quoted["seen_at"] == SEEN.isoformat()


def test_the_two_envelopes_declare_what_they_carry():
    """Both nest `PreferenceOut`, and both have exactly one other job: the read says
    which keys are **missing**, and the write says which of four things happened.

    The read carries a third list since Unit 30d-1. `proposals` is beside
    `preferences` rather than inside a card, and this assertion is where that shows:
    a proposal is not a state of the preference in force, it is a different row
    that has not taken effect."""
    assert set(get_type_hints(PreferencesOut)) == {
        "as_of",
        "preferences",
        "missing",
        "proposals",
    }
    assert set(get_type_hints(PreferenceWriteOut)) == {"outcome", "key", "preference"}
    assert set(get_type_hints(SeenOut)) == {"marked"}


def test_one_proposal_emits_exactly_its_declared_keys():
    """`_proposal_out` is the second dict literal on this resource, and it is the one
    with no dataclass behind it at all -- `ProposalRow` has seven fields and the wire
    shape has ten: `current_value` is read from a different row, and `kind` and
    `choices` come from the closed sets, so that a card can render a stored token as a
    label rather than printing `short_term` at somebody."""
    row = ProposalRow(
        id=7,
        key="exclusions",
        value=["Defense", "tobacco"],
        strength="stated",
        quote="I do not want defense stocks",
        created_at=SEEN,
        seen_at=None,
    )
    emitted = _proposal_out(row, ["tobacco"])

    assert set(emitted) == set(get_type_hints(ProposalOut))
    # The two together are the claim a card makes: this is what you have, and this
    # is what it would become. Either one alone is unreadable -- "add defense" says
    # nothing about whether the list is empty or already holds four entries.
    assert emitted["current_value"] == ["tobacco"]
    assert emitted["value"] == ["Defense", "tobacco"]
    # Never rendered, so never seen. `None` rather than the creation time, because
    # the expiry clock reads exactly this field and a default would start it.
    assert emitted["seen_at"] is None
    # The vocabulary travels, as it does on `PreferenceOut`: one decision, one place.
    assert emitted["kind"] == "list"
    assert emitted["choices"] == []


def test_a_proposal_has_no_tier_and_that_is_deliberate():
    """`tier_of` raises on a proposed row, and the wire shape is what keeps that from
    being an inconvenience somebody works around: there is no field for it to go in."""
    assert "tier" not in get_type_hints(ProposalOut)
    assert "attributable" not in get_type_hints(ProposalOut)


def test_the_two_proposal_envelopes_declare_what_they_carry():
    """A decision answers with the *active* preference, not with the proposal: what
    the page re-renders after accepting is a card that is now in force."""
    assert set(get_type_hints(ProposalSeenOut)) == {"outcome", "id"}
    assert set(get_type_hints(ProposalDecisionOut)) == {"outcome", "id", "key", "preference"}
    # `key` is for the page rather than for the caller: every answer removes its own
    # card, so the sentence has to be rendered against the preference it changed, and a
    # page that could not name one confirmed writes that never happened.
    assert get_type_hints(ProposalDecisionOut)["key"] == (str | None)
    assert get_type_hints(ProposalDecisionOut)["preference"] == (PreferenceOut | None)
