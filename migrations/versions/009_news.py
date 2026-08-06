"""009_news -- news_article, news_instrument.

Design doc: Block 02 section 10. DDL only.

published_at and ingested_at must be stored separately -- this is the defence
against lookahead leakage. Replaying a historical moment may only use articles
with ingested_at <= the decision time. Filtering on published_at leaks: an
article published at 09:00 that we only fetched at 11:00 could not possibly
have been known to the model at 09:05.

Only the provider's sentiment score is stored, never an LLM's sentiment
judgement. The LLM's reading belongs in agent_tool_call.result; mixing it in
here would make "data" and "inference" indistinguishable.

Revision ID: 009_news
Revises: 008_reports
"""

from __future__ import annotations

from alembic import op

revision = "009_news"
down_revision = "008_reports"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE news_article (
          id            bigserial PRIMARY KEY,
          url_hash      char(64) NOT NULL UNIQUE,
          url           text NOT NULL,
          title         text NOT NULL,
          source_name   text,
          published_at  timestamptz NOT NULL,
          ingested_at   timestamptz NOT NULL DEFAULT now(),
          src           text NOT NULL,
          raw_sentiment ratio
        )
    """)

    op.execute("""
        CREATE TABLE news_instrument (
          news_article_id bigint NOT NULL REFERENCES news_article(id),
          instrument_id   int    NOT NULL REFERENCES instrument(id),
          sentiment       ratio,
          relevance       ratio,
          PRIMARY KEY (news_article_id, instrument_id)
        )
    """)
    op.execute("CREATE INDEX ON news_instrument (instrument_id)")


def downgrade() -> None:
    for table in ("news_instrument", "news_article"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
