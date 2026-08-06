"""009_news — news_article · news_instrument。

docs/blocks/02-database.md §10。DDL only。

published_at 与 ingested_at 必须分开存——这是时点泄漏的防线。
eval 回放某个历史时刻时只能使用 ingested_at <= 决策时刻 的文章：
文章 9:00 发布但你 11:00 才抓到，模型在 9:05 不可能知道它。

只存 provider 给的情绪分，不存 LLM 生成的情绪判断。LLM 的解读属于
agent_tool_call.result，不是新闻数据。混进来就无法区分"数据"和"推断"。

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
