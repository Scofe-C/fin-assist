"""`POST /v1/alerts` and `POST /v1/alerts/{key}/retire`, over HTTP with a real pool.

The first write path onto `alert_rule`. Every rule before this one was inserted by a
migration, so three claims here have never been made against a database:

**A retired rule is a row, not an absence.** `alert_event.rule_version` points at the
version that fired and migration 005 keeps old versions forever so that what an alert
fired on three months ago can still be answered. So retiring clears `is_current` and the
row stays -- asserted by counting rows, because a `DELETE` that happened to work on a
never-evaluated rule would pass every other test in this file.

**The version is derived.** Retire a key and write it again and the second insert must
be version 2, or it collides on `UNIQUE (user_id, rule_key, version)` -- the failure a
statement hard-coding 1 has, and only on the second create, which is the one nobody runs
by hand.

**Two live rules under one key are refused by the database.** The partial unique index
`(user_id, rule_key) WHERE is_current` is what makes `already_exists` true rather than
raced, and it is exercised by writing the same name twice.

These tests **commit**, because the route owns the transaction, so every key carries a
prefix nothing real would use and `_purge` runs before as well as after: a run killed
mid-test leaves rows the next one inherits, and an inherited row turns a create into an
`already_exists` with nothing to explain it.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import psycopg
import pytest
import pytest_asyncio
from psycopg.rows import dict_row

from app.api import main as api_main
from app.api.deps import TOKEN_HEADER
from app.services.alerts import RULE_CREATE_OUTCOMES, RULE_RETIRE_OUTCOMES
from app.settings import get_settings
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}

PROBE = "zzprobe"
DEMO_USER = 1
# Seeded by migration 020 and the account migration 029's rule is about, so it is a real
# id this user owns rather than one this suite would have to create.
SEEDED_ACCOUNT = 3


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Remove every rule this suite made.

    A plain delete is enough only because nothing here evaluates a rule, so no
    `alert_state` or `alert_event` row ever points at one. That is the same reason the
    product does not offer a delete: with children present this statement would fail on
    a foreign key, which is what `retire_rule` exists to avoid.
    """
    await conn.execute(
        "DELETE FROM alert_rule WHERE user_id = %s AND rule_key LIKE %s", (DEMO_USER, f"{PROBE}%")
    )
    await conn.commit()


@pytest_asyncio.fixture
async def probe(db_available: bool) -> AsyncIterator[psycopg.AsyncConnection]:
    conn = await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=False
    )
    await _purge(conn)
    try:
        yield conn
    finally:
        await _purge(conn)
        await conn.close()


@pytest_asyncio.fixture
async def api(
    monkeypatch: pytest.MonkeyPatch, db_available: bool
) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setenv("DATABASE_URL", target_url())
    monkeypatch.setenv("INTERNAL_API_TOKEN", TOKEN)
    get_settings.cache_clear()

    await open_pool()
    transport = httpx.ASGITransport(app=api_main.app)
    client = httpx.AsyncClient(transport=transport, base_url="http://api")
    try:
        yield client
    finally:
        await client.aclose()
        await close_pool()
        get_settings.cache_clear()


def drawdown(**over: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "name": f"{PROBE} btc drawdown",
        "type": "drawdown_from_ref",
        "account_id": str(SEEDED_ACCOUNT),
        "ref": "prev_close",
        "threshold": "5",
        "sustain_seconds": "60",
    }
    fields.update(over)
    return fields


def concentration(**over: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "name": f"{PROBE} concentration",
        "type": "metric_threshold",
        "metric": "top1_weight",
        "comparator": "gt",
        "threshold": "30",
    }
    fields.update(over)
    return fields


async def _rows(conn: psycopg.AsyncConnection, rule_key: str) -> list[dict]:
    cur = await conn.execute(
        "SELECT version, is_current, spec::text AS spec FROM alert_rule "
        "WHERE user_id = %s AND rule_key = %s ORDER BY version",
        (DEMO_USER, rule_key),
    )
    return list(await cur.fetchall())


# -- writing one ----------------------------------------------------------------


async def test_a_drawdown_rule_is_written_and_says_which_key_it_took(api, probe):
    response = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)

    assert response.status_code == 200
    payload = response.json()
    assert payload["outcome"] == "created"
    assert payload["outcome"] in RULE_CREATE_OUTCOMES
    # The normalised key travels because it is the rule's identity, and deriving it a
    # second time on the client would put the normalisation in two places.
    assert payload["rule_key"] == f"{PROBE}-btc-drawdown"

    rows = await _rows(probe, payload["rule_key"])
    assert [(r["version"], r["is_current"]) for r in rows] == [(1, True)]


async def test_a_threshold_is_typed_in_the_unit_the_page_prints(api, probe):
    """5 means five percent, and the stored spec is the ratio. The other direction --
    a form in ratios against a page in percent -- writes a rule that fires a hundred
    times early, and nothing downstream could tell."""
    await api.post("/v1/alerts", json=drawdown(threshold="5"), headers=HEADERS)

    (row,) = await _rows(probe, f"{PROBE}-btc-drawdown")
    assert '"threshold_pct": "0.05"' in row["spec"]
    # Derived rather than asked for: one fifth, which is what both seeded rules carry.
    assert '"hysteresis_pct": "0.01"' in row["spec"]


async def test_a_portfolio_rule_carries_no_account_and_refuses_one(api, probe):
    created = await api.post("/v1/alerts", json=concentration(), headers=HEADERS)
    assert created.json()["outcome"] == "created"
    (row,) = await _rows(probe, f"{PROBE}-concentration")
    assert '"account_id"' not in row["spec"]
    assert '"scope": "portfolio"' in row["spec"]

    refused = await api.post(
        "/v1/alerts",
        json=concentration(name=f"{PROBE} other", account_id=str(SEEDED_ACCOUNT)),
        headers=HEADERS,
    )
    assert refused.json()["outcome"] == "account_forbidden"


async def test_an_instrument_rule_without_an_account_is_refused(api, probe):
    """Absent is refused, never read as "every account" -- the same rule
    `services/alerts._account_of` applies at the read door, at the write door."""
    response = await api.post("/v1/alerts", json=drawdown(account_id=None), headers=HEADERS)

    assert response.json()["outcome"] == "account_required"
    assert await _rows(probe, f"{PROBE}-btc-drawdown") == []


async def test_an_account_belonging_to_nobody_is_refused(api, probe):
    """Ownership is read, not assumed. `_account_of` refuses a *missing* id and reads no
    further, so an id somebody else owns would pass it and make a rule whose fan-out is
    empty for reasons nothing explains."""
    response = await api.post("/v1/alerts", json=drawdown(account_id="999999"), headers=HEADERS)

    assert response.json()["outcome"] == "unknown_account"


async def test_a_rule_nothing_could_evaluate_is_refused(api, probe):
    """The rule that shapes the module: only what `capability` calls evaluated may be
    created. A form that could write a `trailing_high_n` reference would be a button
    that makes something guaranteed never to fire, rendered on the page as watched."""
    response = await api.post("/v1/alerts", json=drawdown(ref="trailing_high_n"), headers=HEADERS)

    assert response.json()["outcome"] == "unknown_reference"


async def test_a_second_rule_under_one_key_is_refused_by_the_index(api, probe):
    first = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)
    second = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)

    assert first.json()["outcome"] == "created"
    assert second.json()["outcome"] == "already_exists"
    assert second.json()["rule_key"] is None
    assert len(await _rows(probe, f"{PROBE}-btc-drawdown")) == 1


async def test_a_field_this_build_does_not_offer_is_a_422(api, probe):
    """`extra="forbid"`. A dropped field would land in no spec at all --
    which is why this is a 422 and an unusable threshold is a 200 with a token."""
    response = await api.post(
        "/v1/alerts", json=drawdown(vol_estimator="ewma"), headers=HEADERS
    )

    assert response.status_code == 422


# -- taking one out of service ---------------------------------------------------


async def test_retiring_keeps_the_row_and_clears_is_current(api, probe):
    created = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)
    key = created.json()["rule_key"]

    response = await api.post(f"/v1/alerts/{key}/retire", headers=HEADERS)

    assert response.json()["outcome"] == "retired"
    assert response.json()["outcome"] in RULE_RETIRE_OUTCOMES
    # The row survives. `alert_event.rule_version` points at it, and without it there is
    # no way to say what threshold an alert three months ago fired on.
    rows = await _rows(probe, key)
    assert [(r["version"], r["is_current"]) for r in rows] == [(1, False)]


async def test_retiring_twice_is_not_found_the_second_time(api, probe):
    created = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)
    key = created.json()["rule_key"]

    await api.post(f"/v1/alerts/{key}/retire", headers=HEADERS)
    again = await api.post(f"/v1/alerts/{key}/retire", headers=HEADERS)

    assert again.json()["outcome"] == "unknown_rule"
    assert again.json()["rule_key"] is None


async def test_a_key_nobody_wrote_is_not_found(api, probe):
    response = await api.post(f"/v1/alerts/{PROBE}-never-existed/retire", headers=HEADERS)

    assert response.json()["outcome"] == "unknown_rule"


async def test_writing_a_retired_key_again_takes_the_next_version(api, probe):
    """The failure a statement hard-coding version 1 has, and it only appears on the
    second create -- which is the one nobody runs by hand."""
    created = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)
    key = created.json()["rule_key"]
    await api.post(f"/v1/alerts/{key}/retire", headers=HEADERS)

    again = await api.post("/v1/alerts", json=drawdown(), headers=HEADERS)

    assert again.json()["outcome"] == "created"
    rows = await _rows(probe, key)
    assert [(r["version"], r["is_current"]) for r in rows] == [(1, False), (2, True)]


async def test_a_retired_rule_leaves_the_list(api, probe):
    """The reader-visible half. `get_alerts` is rule-first over `current_rules`, so a
    row that stops being current stops being an alert without anything else moving."""
    created = await api.post("/v1/alerts", json=concentration(), headers=HEADERS)
    key = created.json()["rule_key"]

    listed = await api.get("/v1/alerts", headers=HEADERS)
    assert any(row["rule_key"] == key for row in listed.json()["alerts"])

    await api.post(f"/v1/alerts/{key}/retire", headers=HEADERS)

    after = await api.get("/v1/alerts", headers=HEADERS)
    assert all(row["rule_key"] != key for row in after.json()["alerts"])
