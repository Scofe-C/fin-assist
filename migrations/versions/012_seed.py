"""012_seed — app_user id=1。

docs/blocks/02-database.md §14。

单用户自托管，所以 app_user 是固定的一行。这条 seed 的作用是**让 FK 有东西可指**，
不是建账号——密码在 Block 03/06 的登录流里设置，这里放一个不可能匹配任何输入的
占位 hash。

password_hash 用 '!' 而非空串：argon2 的校验函数遇到 '!' 会直接判失败，
遇到空串在某些实现里会走进未定义分支。给一个**确定失败**的值比给一个空值安全。

不 seed instrument / watchlist：T2 预置清单（AAPL/AMZN/GOOGL/MSFT/NVDA/META/TSLA）
和 T3 基准（SPY/QQQ/2800.HK/510300.SS）需要同时写 instrument_alias 的
provider_symbol 映射，而 provider 的符号格式要等 Unit 4 定 provider protocol 之后
才确定。现在硬编码会在 Unit 4 变成需要改数据的 migration。

ON CONFLICT DO NOTHING：migration 重跑不炸。

Revision ID: 012_seed
Revises: 011_portfolio_metric
"""

from __future__ import annotations

from alembic import op

revision = "012_seed"
down_revision = "011_portfolio_metric"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        INSERT INTO app_user (id, email, password_hash, base_currency, timezone)
        VALUES (1, 'dev@localhost', '!', 'USD', 'America/New_York')
        ON CONFLICT (id) DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM app_user WHERE id = 1")
