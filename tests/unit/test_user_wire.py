"""`domain.contact`, the contact endpoint's wire shapes, and where a mail's address comes from.

Three halves of one decision: what a typed address has to satisfy, what the endpoint that
takes it is allowed to emit, and the claim that neither of those follows a mail already
queued. Nothing here needs a database -- the rules are pure and `build_message` is a
renderer, which is the whole reason they live where a test can reach them.

`CONTACT_OUTCOMES` is a fourth closed set over one `outcome` string, after
`WRITE_OUTCOMES`, `CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES`. The thing worth guarding is
that it stays its own vocabulary: a token appearing in the wrong one renders a sentence
about a different action.
"""

from __future__ import annotations

import inspect
from typing import get_type_hints

import pytest

from app.api.v1.user import EmailBody
from app.domain import contact
from app.domain.preferences import PREF_KEYS, WRITE_OUTCOMES
from app.services.accounts import CREATE_OUTCOMES, DEACTIVATE_OUTCOMES
from app.services.outbox import build_message
from app.services.user import CONTACT_OUTCOMES, ContactOut, ContactWriteOut

# -- what a typed address has to satisfy ---------------------------------------


@pytest.mark.parametrize(
    "address",
    [
        "somebody@example.com",
        "first.last@example.co.uk",
        "user+tag@mail.example.com",
        "UPPER@Example.COM",
        "x@y.z",
    ],
)
def test_a_plausible_address_is_accepted(address):
    """Generous on purpose. The only proof an address works is a message arriving."""
    assert contact.check_email(address) is None


@pytest.mark.parametrize(
    "address",
    [
        "",
        "   ",
        "nobody",
        "no domain@example.com",
        "two@@example.com",
        "a@b@example.com",
        "@example.com",
        "nobody@",
        "nobody@example",
        "nobody@.com",
        "nobody@example.",
        "nobody@exa..mple.com",
    ],
)
def test_a_typo_is_refused_with_the_one_token(address):
    assert contact.check_email(address) == contact.INVALID_EMAIL


def test_the_seed_address_is_not_one_a_person_could_enter():
    """`dev@localhost` has no dot in its domain, so this form would refuse it.

    Asserted rather than left as a surprise. The seed is a sink for MailHog and not
    anybody's address, and a rule that accepted it would be a rule that accepts every
    bare hostname -- which nothing this build can reach is addressable by.
    """
    assert contact.check_email("dev@localhost") == contact.INVALID_EMAIL


def test_trimming_happens_and_case_folding_does_not():
    """The local part is case-sensitive per RFC 5321, so folding changes the address."""
    assert contact.normalise_email("  a@b.com  ") == "a@b.com"
    assert contact.normalise_email("Alice@Example.COM") == "Alice@Example.COM"


def test_the_check_does_not_depend_on_whether_the_caller_normalised():
    padded = "   somebody@example.com   "
    assert contact.check_email(padded) == contact.check_email(contact.normalise_email(padded))


def test_a_bound_is_a_bound():
    at_limit = "a" * (contact.EMAIL_MAX - len("@example.com")) + "@example.com"
    assert len(at_limit) == contact.EMAIL_MAX
    assert contact.check_email(at_limit) is None
    assert contact.check_email("a" + at_limit) == contact.INVALID_EMAIL


# -- the vocabulary ------------------------------------------------------------


def test_the_refusals_are_a_tuple_and_the_outcomes_contain_them():
    """A single refusal stays a tuple, so a second rule extends rather than restructures."""
    assert isinstance(contact.EMAIL_REFUSALS, tuple)
    for refusal in contact.EMAIL_REFUSALS:
        assert refusal in CONTACT_OUTCOMES


def test_the_refusal_token_belongs_to_no_other_vocabulary():
    """`updated` and `unchanged` are shared and mean the same thing everywhere.

    `invalid_email` is not, and must not be: it is the one token here that names a rule,
    and a page reading it out of the wrong set would word it as a different action.
    """
    others = set(WRITE_OUTCOMES) | set(CREATE_OUTCOMES) | set(DEACTIVATE_OUTCOMES)
    assert contact.INVALID_EMAIL not in others
    assert set(CONTACT_OUTCOMES) - others == {contact.INVALID_EMAIL}


def test_an_address_is_not_a_preference():
    """No key for it, so nothing can reach a prompt through `preferences_of`."""
    for key in PREF_KEYS:
        assert "email" not in key
        assert "contact" not in key


# -- the wire shapes -----------------------------------------------------------


def test_the_response_shapes_are_walked_at_depth():
    """`ContactOut` is nested inside `ContactWriteOut`.

    A top-level assertion would guard two keys and leave the nested one unguarded, which
    is the reason `test_preferences_wire` states for doing this per envelope. FastAPI
    validates a response against the declared type and **silently drops** undeclared keys,
    so a field added to the serializer and not to the type disappears without an error.
    """
    assert set(get_type_hints(ContactWriteOut)) == {"outcome", "contact"}
    assert set(get_type_hints(ContactOut)) == {"email"}


def test_the_request_body_forbids_what_it_does_not_declare():
    assert EmailBody.model_config["extra"] == "forbid"
    assert set(EmailBody.model_fields) == {"email"}


def test_the_wire_bound_is_looser_than_the_rule():
    """The 422 is for a hostile body, not for a long address.

    If the two were equal, an over-long address would be refused by the framework as a
    malformed request rather than by `check_email` as a bad address -- and the page would
    have no token to word.
    """
    (bound,) = [m for m in EmailBody.model_fields["email"].metadata if hasattr(m, "max_length")]
    assert bound.max_length > contact.EMAIL_MAX


# -- where a queued mail's address comes from ----------------------------------


def test_a_queued_mail_carries_its_own_recipient():
    """Changing the stored address does not redirect a mail already written.

    The address is captured when the row is enqueued -- `store/alerts` joins
    `u.email AS user_email` on the rule fan-out, `agent_report` reads it through
    `users.fetch` -- and this renderer reads `to` straight off the payload.

    Asserted here rather than end to end because a queued-but-unsent row has a short
    window: a test that waited for one would be a test that quietly stops running.
    """
    message = build_message(
        {
            "to": "queued@example.com",
            "subject": "an alert fired",
            "rendered": "the body",
        }
    )
    assert message["To"] == "queued@example.com"


def test_the_renderer_has_no_way_to_look_an_address_up():
    """The structural half of the claim above, and the half that cannot rot.

    `build_message` takes the payload and nothing else -- no user id, no connection -- so
    "it reads the stored address at send time" is not a change somebody could make here
    without changing the signature. Checked through `inspect` rather than by reading the
    source text: an assertion made on source is satisfied by a docstring, which this
    repository has now paid for five times.
    """
    assert list(inspect.signature(build_message).parameters) == ["payload"]
