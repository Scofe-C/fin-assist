"""001_domains — 精度锚定的 5 个 DOMAIN。

docs/blocks/02-database.md §1。

DOMAIN 只做精度锚定，不放业务 CHECK（currency_code 是唯一例外，它约束的是
格式不是业务）。DOMAIN 里的 NOT NULL 是陷阱——LEFT JOIN 产生 NULL 时会出问题，
所以 NOT NULL 一律写在列上。

⚠️ 本 migration 之后必须立刻实测：psycopg3 能否把 DOMAIN 列读回 Decimal
而不是 str。见 tests/contract/test_domain_decimal.py。该测试失败则
DOMAIN 整个方案退回裸 numeric（02-database.md:35-38 明确要求做这个实测）。

**实测结果：psycopg3 没问题，但抓到了另一个坑。**
文档原文的 DOMAIN 名 `money` 与 PostgreSQL 内建的 `pg_catalog.money` 重名。
`CREATE DOMAIN money` 会**成功**（建在 public 下），但 pg_catalog 隐式排在
search_path 最前，所以后续 `fee money` 拿到的是**内建 money 类型**——
一个精度由 lc_monetary 决定、输出带货币符号（'$0.99'）的定点类型，
读回来是 str 不是 Decimal。全程零警告。

对一个第一条铁律是"禁止 float 处理金额"的项目，这是最坏的一种静默替换，
所以 DOMAIN 改名为 `amt`。防线见 tests/contract/test_domain_decimal.py 里的
test_no_domain_is_shadowed_by_pg_catalog。

Revision ID: 001_domains
Revises:
"""

from __future__ import annotations

from alembic import op

revision = "001_domains"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE DOMAIN qty   AS numeric(38,18)")
    op.execute("CREATE DOMAIN px    AS numeric(38,18)")
    # 原名 money，与 pg_catalog.money 重名被遮蔽，见文件头
    op.execute("CREATE DOMAIN amt   AS numeric(20,4)")
    op.execute("CREATE DOMAIN ratio AS numeric(12,8)")
    op.execute("CREATE DOMAIN currency_code AS char(3) CHECK (VALUE ~ '^[A-Z]{3}$')")


def downgrade() -> None:
    for name in ("currency_code", "ratio", "amt", "px", "qty"):
        op.execute(f"DROP DOMAIN IF EXISTS {name}")
