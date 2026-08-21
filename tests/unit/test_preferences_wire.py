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
    SeenOut,
    _out,
)

SEEN = datetime(2026, 8, 1, tzinfo=UTC)


def entry(**overrides: object) -> prefs.PreferenceEntry:
    fields: dict = dict(
        key="risk_tolerance", value="moderate", source="default", status="active"
    )
    fields.update(overrides)
    return prefs.PreferenceEntry(**fields)


def test_one_preference_emits_exactly_its_declared_keys():
    emitted = _out(entry())
    assert set(emitted) == set(get_type_hints(PreferenceOut))
    # A choice key has no length limit, and that is `None` rather than a large
    # number: "no limit" and "a limit of 10000" are different claims, and a form
    # would enforce the second one.
    assert emitted["max_length"] is None
    assert emitted["max_items"] is None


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
    which keys are **missing**, and the write says which of four things happened."""
    assert set(get_type_hints(PreferencesOut)) == {"as_of", "preferences", "missing"}
    assert set(get_type_hints(PreferenceWriteOut)) == {"outcome", "key", "preference"}
    assert set(get_type_hints(SeenOut)) == {"marked"}
