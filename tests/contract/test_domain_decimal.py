"""DOMAIN 类型能否读回 Decimal —— 本单元的硬门槛。

docs/blocks/02-database.md:35-38（也是该 block 的 open question）：
    asyncpg/psycopg3 应能自动解析 domain 到基础类型 codec，但**未验证**。
    → 第一个 migration 之后立刻实测：插入一个 money 列并读回，确认拿到 Decimal
    而非 str 或报错。若有问题，DOMAIN 整个方案退回裸 numeric。

**这个文件失败 = DOMAIN 方案作废，不是"改改测试"**。
拿到 str 意味着每一处读金额都要手工转换，而漏掉任何一处就是一个静默的
精度 bug——那正是 DOMAIN 想避免的。

背景：PostgreSQL 在 RowDescription 里对 DOMAIN 列报告的是**基础类型的 OID**，
所以驱动理论上根本看不见 DOMAIN 的存在。这个测试就是验证这个"理论上"。
"""

from __future__ import annotations

from decimal import Decimal

import psycopg
import pytest

# (DOMAIN 名, 写入值, 期望读回值)
# 每个值都挑在该 DOMAIN 的精度边界上，顺便验证精度没被截断。
DOMAIN_CASES = [
    ("amt", Decimal("12345.6789"), Decimal("12345.6789")),               # numeric(20,4) 法币金额
    ("qty", Decimal("0.000000000000000001"), Decimal("1E-18")),          # numeric(38,18)
    ("px", Decimal("0.000000000000000123"), Decimal("1.23E-16")),        # 山寨币极小单价
    ("ratio", Decimal("0.05000000"), Decimal("0.05000000")),             # numeric(12,8)
]


@pytest.mark.parametrize(("domain", "written", "expected"), DOMAIN_CASES)
async def test_domain_roundtrips_as_decimal(
    conn: psycopg.AsyncConnection, domain: str, written: Decimal, expected: Decimal
) -> None:
    await conn.execute(f"CREATE TEMP TABLE probe_{domain} (v {domain}) ON COMMIT DROP")
    await conn.execute(f"INSERT INTO probe_{domain} (v) VALUES (%s)", (written,))
    cur = await conn.execute(f"SELECT v FROM probe_{domain}")
    row = await cur.fetchone()
    assert row is not None

    value = row["v"]
    assert isinstance(value, Decimal), (
        f"{domain} 读回了 {type(value).__name__} 而不是 Decimal。"
        " DOMAIN 方案作废，退回裸 numeric（02-database.md:35-38）。"
    )
    assert value == expected, f"{domain} 精度被改变：写入 {written}，读回 {value}"


async def test_currency_code_domain_enforces_format(conn: psycopg.AsyncConnection) -> None:
    """currency_code 是唯一带 CHECK 的 DOMAIN，约束的是格式不是业务。"""
    await conn.execute("CREATE TEMP TABLE probe_cc (v currency_code) ON COMMIT DROP")
    await conn.execute("INSERT INTO probe_cc (v) VALUES ('USD')")

    with pytest.raises(psycopg.errors.CheckViolation):
        await conn.execute("INSERT INTO probe_cc (v) VALUES ('usd')")
    await conn.rollback()


async def test_real_table_column_also_returns_decimal(conn: psycopg.AsyncConnection) -> None:
    """临时表能过不代表真表能过——真表的列走的是同一条 codec 路径，一并钉住。

    txn 一行同时用到 qty(quantity) · px(price) · money(fee) · ratio(split_ratio)。
    """
    cur = await conn.execute("""
        INSERT INTO instrument (asset_class, exchange, display_symbol, currency, name)
        VALUES ('equity', 'XNAS', '__TEST__', 'USD', 'contract test')
        RETURNING id
    """)
    instrument = await cur.fetchone()
    assert instrument is not None

    await conn.execute(
        """
        INSERT INTO txn (user_id, instrument_id, kind, trade_date,
                         quantity, price, fee, currency)
        VALUES (1, %s, 'buy', DATE '2026-08-05', %s, %s, %s, 'USD')
        """,
        (instrument["id"], Decimal("1.5"), Decimal("123.4567"), Decimal("0.9900")),
    )
    cur = await conn.execute(
        "SELECT quantity, price, fee FROM txn WHERE instrument_id = %s", (instrument["id"],)
    )
    row = await cur.fetchone()
    assert row is not None

    for column in ("quantity", "price", "fee"):
        assert isinstance(row[column], Decimal), f"txn.{column} 读回了 {type(row[column])}"
    assert row["quantity"] == Decimal("1.5")
    assert row["price"] == Decimal("123.4567")
    assert row["fee"] == Decimal("0.99")


async def test_no_domain_is_shadowed_by_pg_catalog(conn: psycopg.AsyncConnection) -> None:
    """没有任何 public DOMAIN 与 pg_catalog 的类型重名。

    这道防线是被真事故逼出来的：文档原本把法币金额的 DOMAIN 叫 `money`，
    而 PostgreSQL 内建就有 `pg_catalog.money`。`CREATE DOMAIN money` 成功，
    但 pg_catalog 隐式排在 search_path 最前，于是 `fee money` 悄悄拿到了
    内建类型——精度由 lc_monetary 决定、读回来是 '$0.99' 这样的 str。
    **全程零警告**，只有把值读回来比对类型才看得见。

    所以不能只测"现有 DOMAIN 好使"，要测"没有下一个 money"。
    """
    cur = await conn.execute("""
        SELECT d.typname
        FROM pg_type d JOIN pg_namespace dn ON dn.oid = d.typnamespace
        WHERE dn.nspname = 'public' AND d.typtype = 'd'
          AND EXISTS (
            SELECT 1 FROM pg_type b JOIN pg_namespace bn ON bn.oid = b.typnamespace
            WHERE bn.nspname = 'pg_catalog' AND b.typname = d.typname
          )
    """)
    shadowed = [row["typname"] for row in await cur.fetchall()]
    assert shadowed == [], (
        f"这些 DOMAIN 被 pg_catalog 同名类型遮蔽，列会静默拿到内建类型：{shadowed}。"
        " 改名，别用 schema 限定——漏写一处就是一个静默的精度 bug。"
    )


async def test_every_domain_column_resolves_to_public(conn: psycopg.AsyncConnection) -> None:
    """反向确认：所有本该是 DOMAIN 的列，实际类型都在 public 而非 pg_catalog。"""
    cur = await conn.execute("""
        SELECT c.relname AS table_name, a.attname, n.nspname AS type_schema, t.typname
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_type t ON t.oid = a.atttypid
        JOIN pg_namespace n ON n.oid = t.typnamespace
        JOIN pg_namespace cn ON cn.oid = c.relnamespace
        WHERE cn.nspname = 'public' AND c.relkind IN ('r','p') AND a.attnum > 0
          AND t.typname IN ('amt','qty','px','ratio','currency_code','money')
    """)
    rows = await cur.fetchall()
    assert rows, "一个 DOMAIN 列都没找到？migration 没跑全"
    offenders = [r for r in rows if r["type_schema"] != "public"]
    assert offenders == [], f"这些列拿到了 pg_catalog 类型而非 DOMAIN：{offenders}"


async def test_seed_user_exists(conn: psycopg.AsyncConnection) -> None:
    """012_seed 的 app_user id=1。上面那个测试的 FK 依赖它。"""
    cur = await conn.execute("SELECT id, base_currency FROM app_user WHERE id = 1")
    row = await cur.fetchone()
    assert row is not None, "012_seed 没跑？"
    assert row["base_currency"] == "USD"
