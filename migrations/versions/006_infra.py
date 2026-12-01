"""006_infra -- job and outbox.

Design doc: Block 02 section 6, Block 01 section 2.

Must run after 005: outbox.alert_event_id has an FK to alert_event.

Postgres doubles as the job queue instead of pulling in Celery. The
deciding reason is that the alert and its outbox row commit atomically:
"the alert fired but no email was ever queued" cannot happen. Delivery is
at-least-once -- dedup_key prevents duplicate rows, not duplicate sends.
A mail is resent if SMTP accepted it before the commit, or if the sender
lost its job lease mid-send.

Two idempotency mechanisms, both nothing more than a unique constraint:

    UNIQUE (kind, idempotency_key)   one evaluation per minute bucket, even
                                     across process restarts, clock skew, or
                                     two worker replicas running at once
    outbox.dedup_key UNIQUE          a repeated insert hits the constraint
                                     and becomes a no-op

The uniqueness on job is (kind, idempotency_key), NOT idempotency_key
alone. A global unique index would make the key namespace shared across
job kinds, so two kinds that happen to build the same bucket string would
collide -- and because the enqueue path uses ON CONFLICT DO NOTHING, the
loser would silently never run and nothing would error. Scoping the
constraint by kind turns a naming convention into a structural guarantee:
no prefix discipline required, and cross-kind collision is impossible.
(NULL keys still never conflict, so jobs with no natural idempotency just
insert.)

The two partial indexes are hot paths: job is scanned every minute, outbox
every 30 seconds.

job.state 'failed' is reserved: the CHECK admits it and no code writes it.

Revision ID: 006_infra
Revises: 005_alerts
"""

from __future__ import annotations

from alembic import op

revision = "006_infra"
down_revision = "005_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE job (
          id            bigserial PRIMARY KEY,
          kind          text NOT NULL,
          payload       jsonb NOT NULL,
          traceparent   text NOT NULL,
          idempotency_key text,
          trading_day   date,
          run_after     timestamptz NOT NULL DEFAULT now(),
          attempts      int NOT NULL DEFAULT 0,
          max_attempts  int NOT NULL DEFAULT 5,
          state         text NOT NULL DEFAULT 'queued'
                          CHECK (state IN ('queued','running','done','failed','dead')),
          last_error    text,
          locked_by     text, locked_at timestamptz,
          created_at    timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT job_idem_uq UNIQUE (kind, idempotency_key)
        )
    """)
    op.execute("CREATE INDEX ON job (state, run_after) WHERE state = 'queued'")

    op.execute("""
        COMMENT ON COLUMN job.trading_day IS
        'Exchange trading day this job''s work belongs to. NOT created_at::date -- a '
        'US-market job enqueued at 21:00 ET still belongs to that session''s day, and '
        'the CN/HK trading day differs again. NULL for jobs not tied to a trading day. '
        'The daily dependency chain checks completion with '
        '(kind, trading_day, state=''done''); see Block 01 section 7.'
    """)
    op.execute("""
        COMMENT ON COLUMN job.last_error IS
        'Failure reason from the most recent attempt. Kept so a dead job can be '
        'diagnosed without correlating against process logs by timestamp.'
    """)
    op.execute("""
        COMMENT ON CONSTRAINT job_idem_uq ON job IS
        'Scoped by kind on purpose: a global unique key would let two job kinds '
        'collide on the same bucket string, and ON CONFLICT DO NOTHING would make '
        'the loser silently never run.'
    """)

    # payload.rendered is already complete when the row is written, so the
    # email can be sent immediately; payload.narrative is optional. The row
    # is written with next_attempt_at = now + 20s to give the
    # enrich_alert_narrative job a window. If the narrative is not ready by
    # then, the plain template version goes out -- a risk notification is
    # never lost because language generation failed.
    op.execute("""
        CREATE TABLE outbox (
          id            bigserial PRIMARY KEY,
          dedup_key     text NOT NULL UNIQUE,
          channel       text NOT NULL,
          payload       jsonb NOT NULL,
          traceparent   text NOT NULL,
          alert_event_id bigint REFERENCES alert_event(id),
          state         text NOT NULL DEFAULT 'pending'
                          CHECK (state IN ('pending','sent','failed','abandoned')),
          attempts      int NOT NULL DEFAULT 0,
          next_attempt_at timestamptz NOT NULL DEFAULT now(),
          last_error    text,
          created_at    timestamptz NOT NULL DEFAULT now(),
          sent_at       timestamptz
        )
    """)
    op.execute("CREATE INDEX ON outbox (state, next_attempt_at) WHERE state = 'pending'")


def downgrade() -> None:
    for table in ("outbox", "job"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
