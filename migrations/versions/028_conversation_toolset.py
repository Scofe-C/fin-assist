"""028_conversation_toolset -- what a thread was opened under, so a second turn can refuse.

ARCHITECTURE section 6 promises that within one thread the tool list, the skill index
and the preference snapshot are frozen. Only the third has ever been enforceable: a
thread could not outlive a request, so there was no second turn for a moved toolset to
be observed by. Multi-turn is the first thing that can break the other two, and this
column is what lets it be caught rather than absorbed.

`docs/blocks/04-agent-harness.md` states the rule as a hard constraint and gives the
mechanism: "the tool list is frozen within a Thread. A new tool takes effect for new
Threads only." A running process cannot hold an older registry, so the honest reading
is not "serve turn seven the old tools" -- it is "turn seven does not happen on this
thread". That is what `domain/threads.resumable` answers and this column is what it
reads.

`skillset_version` already exists, from migration 007, and has never been written by
anything: the entire codebase issues two statements against `conversation` -- an
`INSERT (user_id, preference_snapshot)` and a `SELECT preference_snapshot`. So this
migration adds the column that was missing and gives both their first writer in the
same unit.

## NULL means "refuse", not "matches"

Nullable, because every row written before this migration has no toolset version and
backfilling one would be inventing a fact. The consequence has to be stated where a
reader of the schema meets it: a comparison that treated NULL as equal would let every
pre-migration thread resume under a changed toolset, which is exactly the case the
column exists for. So `resumable` refuses on NULL, and this is the
missing-is-not-zero rule applied to a resume check rather than to a figure.

## Why not `prompt_version` as well

Segment [1] sits inside the cached prefix too, so a moved prompt version has the same
cache consequence. It is deliberately not here: section 6 names three things and the
prompt is not one of them, and adding it would settle a question nobody has asked --
whether a `chat@` bump is breaking for a thread in flight. A recorded non-extension
rather than an omission.

Revision ID: 028_conversation_toolset
Revises: 027_one_reversal_per_txn
"""

from __future__ import annotations

from alembic import op

revision = "028_conversation_toolset"
down_revision = "027_one_reversal_per_txn"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE conversation ADD COLUMN toolset_version text")
    op.execute(
        "COMMENT ON COLUMN conversation.toolset_version IS "
        "'The toolset this thread was opened under. NULL means unknown, and an unknown "
        "version refuses a second turn rather than matching one -- see "
        "domain/threads.resumable. Rows written before migration 028 carry NULL.'"
    )
    # The column beside it has existed since 007 with no writer at all. Saying so here
    # is cheaper than a reader working out whether the NULLs mean anything.
    op.execute(
        "COMMENT ON COLUMN conversation.skillset_version IS "
        "'The skill index this thread was opened under, read by domain/threads.resumable. "
        "Unwritten before Unit 45, so older rows carry NULL and are treated the same way "
        "toolset_version NULL is.'"
    )


def downgrade() -> None:
    # Dropping the column discards a guarantee and no conversation, which is what makes
    # this one line. The `COMMENT ON` goes with it.
    op.execute("ALTER TABLE conversation DROP COLUMN IF EXISTS toolset_version")
    op.execute("COMMENT ON COLUMN conversation.skillset_version IS NULL")
