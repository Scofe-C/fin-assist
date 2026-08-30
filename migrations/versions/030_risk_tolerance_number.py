"""030_risk_tolerance_number -- retire a vocabulary, rather than translate it.

`risk_tolerance` stops being one of `conservative` / `moderate` / `aggressive` and
becomes a whole percent: the peak-to-trough fall the user is willing to hold through.
`domain/preferences.VALUE_KINDS` says `number` and `normalise` refuses anything else,
so every stored row whose value is a JSON string is now a value the code cannot read.

## Why nothing is translated

The obvious migration maps `moderate` to 20 and keeps the row's `source` and
`seen_at`, which would preserve the tier and leave the assistant free to say "your 20%
limit". That is putting a number in somebody's mouth. The tier is a claim about
evidence -- `form_active` means *this person filled in a form saying so* -- and nobody
has ever filled in a form saying 20. The word they chose does not carry a percentage;
this file would be inventing one and then attributing it.

So the vocabulary is retired and no opinion is carried across. It is the same refusal
`domain/ledger` makes for a chain of corrections: a plausible answer that is wrong is
worse than an absent one.

## Why no replacement row is written

There is a mechanism for exactly this and it is not a migration.
`services/preferences.ensure_all_defaults` gives every user an active row for every key
at worker boot, from `DEFAULTS` -- with `source='default'` and `seen_at` NULL, which is
`DEFAULT_UNSEEN`: a fallback the assistant is forbidden to attribute and, since Unit 57,
forbidden to quote the digits of. That is precisely the state this change should leave
people in, and Block 02's reason for the mechanism existing was that a data migration
per key does not scale. Writing one here would be the second copy.

Reads in the gap are covered: `defaults_for` fills a missing key from the same constant.

## The two statuses are treated differently on purpose

An `active` row is superseded -- it was the answer and now there is a newer one. A
`proposed` row is **rejected**, because it is an offer that can still be accepted, and
accepting a string after this migration would call `normalise` and raise inside a
request. Two states, two closed-set members, and neither is a stand-in for the other.

Revision ID: 030_risk_tolerance_number
Revises: 029_alert_rule_account
"""

from __future__ import annotations

from alembic import op

revision = "030_risk_tolerance_number"
down_revision = "029_alert_rule_account"
branch_labels = None
depends_on = None

PREF_KEY = "risk_tolerance"

# Set-based and not scoped to a user id, unlike 029. That one named a single seeded
# row because the decision it encoded was about that row; this is about a value space,
# so it applies to whoever has one.
_STRING_VALUED = f"pref_key = '{PREF_KEY}' AND jsonb_typeof(pref_value) = 'string'"


def upgrade() -> None:
    op.execute(
        f"""
        UPDATE user_preference SET status = 'superseded'
        WHERE {_STRING_VALUED} AND status = 'active'
        """  # noqa: S608  module-level constants, no user input
    )
    op.execute(
        f"""
        UPDATE user_preference SET status = 'rejected', rejected_at = now()
        WHERE {_STRING_VALUED} AND status = 'proposed'
        """  # noqa: S608
    )


def downgrade() -> None:
    # The numeric rows leave `active` first, because `UNIQUE (user_id, pref_key) WHERE
    # status = 'active'` means the old value cannot come back while a new one holds the
    # slot. Same ordering any partial unique index imposes, and 029's.
    op.execute(
        f"""
        UPDATE user_preference SET status = 'superseded'
        WHERE pref_key = '{PREF_KEY}' AND status = 'active'
          AND jsonb_typeof(pref_value) = 'number'
        """  # noqa: S608
    )
    # The newest string row per user, which is the one `upgrade` retired: a write
    # supersedes its predecessor, so the row that was active is by construction the
    # last one written. Identified that way rather than by a marker column, and the
    # difference is worth stating -- this restores *a* correct row rather than proving
    # it is the same one, and on a table with no spare column that is the honest limit.
    op.execute(
        f"""
        UPDATE user_preference SET status = 'active'
        WHERE id IN (
            SELECT DISTINCT ON (user_id) id FROM user_preference
            WHERE {_STRING_VALUED} AND status = 'superseded'
            ORDER BY user_id, created_at DESC, id DESC
        )
        """  # noqa: S608
    )
