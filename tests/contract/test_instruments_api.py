"""`/v1/instruments` and `/v1/venues` over HTTP, with a real pool.

Three claims the service-level tests cannot make, because all three are about what
happens at the edge of a transaction the service does not own.

**A refusal commits nothing.** `create_instrument` raises `AliasConflict` on a symbol
another instrument owns, and the instrument row is already written when it does -- a
Python exception does not abort a Postgres transaction, so what undoes the row is the
route's `async with pool.connection()` ending badly. That is a property of the route, and
the only place to observe it is after the response, on another connection.

**A refusal is a 200 with a token.** Eight outcomes, and only a malformed *shape* is a
422. `check_openapi_drift` guards what a handler declares, so a branch answered with
`problem+json` would be absent from `openapi.json` and reach the frontend as `unknown`.

**A create really commits.** Everything else in this suite rolls back by construction,
which means nothing else proves the write survives. This one cleans up after itself
instead, and the cleanup is the reason the symbol is one no exchange lists.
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
from app.domain.venues import VENUE_NAMES
from app.services.instruments import CREATE_OUTCOMES
from app.settings import get_settings
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}

# Not a real listing anywhere, on purpose. These tests commit, so the symbol has to be
# one that can never collide with a seed migration, a demo fixture or a symbol a reader
# might later add by hand -- and `_purge` has to be able to find every row it made.
PROBE = "ZZPROBE"
TAKEN = "AAPL"


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Aliases first: `instrument_alias.instrument_id` is a foreign key.

    The job rows go too. They are keyed `backfill:{id}` and the id is a serial, so a
    leftover from one run would be claimed by the next instrument to take that number --
    which is the sort of cross-test coupling that produces a failure nobody can reproduce.
    """
    cur = await conn.execute(
        "SELECT id FROM instrument WHERE display_symbol LIKE %s", (f"{PROBE}%",)
    )
    ids = [row["id"] for row in await cur.fetchall()]
    if ids:
        await conn.execute(
            "DELETE FROM job WHERE idempotency_key = ANY(%s)",
            ([f"backfill:{i}" for i in ids],),
        )
        await conn.execute("DELETE FROM instrument_alias WHERE instrument_id = ANY(%s)", (ids,))
        await conn.execute("DELETE FROM instrument WHERE id = ANY(%s)", (ids,))
    await conn.execute("DELETE FROM instrument_alias WHERE provider_symbol LIKE %s", (f"{PROBE}%",))
    await conn.commit()


@pytest_asyncio.fixture
async def probe(db_available: bool) -> AsyncIterator[psycopg.AsyncConnection]:
    """A committing connection, cleaned before and after.

    Before as well as after, because a run killed mid-test leaves rows this suite would
    otherwise inherit -- and inheriting them turns a create into an `already_exists` with
    no explanation.
    """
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
    """The real app on its own pool. `ASGITransport` does not run the lifespan, so the
    pool this endpoint needs is opened here."""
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


def body(**overrides: object) -> dict[str, object]:
    return {
        "exchange": "XNAS",
        "display_symbol": PROBE,
        "asset_class": "equity",
        "currency": "USD",
    } | overrides


# -- the venue read --------------------------------------------------------------


async def test_the_venues_endpoint_lists_every_admissible_market(api: httpx.AsyncClient):
    response = await api.get("/v1/venues", headers=HEADERS)
    assert response.status_code == 200
    payload = response.json()
    assert [v["exchange"] for v in payload["venues"]] == list(VENUE_NAMES)
    for venue in payload["venues"]:
        assert venue["asset_classes"]
        assert venue["currencies"]
        # The two sentences the page has to write: which feed will carry it, and which
        # source its history comes from.
        assert venue["stream_src"] and venue["bar_src"]


# -- the write -------------------------------------------------------------------


async def test_a_create_commits_and_reports_its_backfill(
    api: httpx.AsyncClient, probe: psycopg.AsyncConnection
):
    """The one test in this suite that proves a write survives its own transaction.

    Everything else rolls back by construction, which means nothing else can tell a
    committed row from an uncommitted one.
    """
    response = await api.post("/v1/instruments", headers=HEADERS, json=body())
    assert response.status_code == 200
    payload = response.json()
    assert payload["outcome"] == "created"
    assert payload["backfill_enqueued"] is True
    assert payload["live_after_restart"] is True

    cur = await probe.execute(
        "SELECT id, exchange, currency FROM instrument WHERE display_symbol = %s", (PROBE,)
    )
    row = await cur.fetchone()
    assert row is not None
    assert row["id"] == payload["instrument_id"]

    cur = await probe.execute(
        "SELECT kind FROM job WHERE idempotency_key = %s", (f"backfill:{row['id']}",)
    )
    assert await cur.fetchone() is not None


async def test_the_route_commits_nothing_when_an_alias_collides(
    api: httpx.AsyncClient, probe: psycopg.AsyncConnection
):
    """The claim the service test cannot make, and the reason `AliasConflict` is an
    exception rather than a returned token.

    `AAPL` on XNYS passes `(exchange, display_symbol)` -- the seeded one is on XNAS --
    and then collides on `('alpaca', 'AAPL')`. At the moment of the raise the instrument
    row **exists** in the open transaction; a returned refusal would have been a clean
    exit, the pool's context manager would have committed, and the table would hold an
    instrument with no bar source, created by a call that said it had refused.
    """
    response = await api.post(
        "/v1/instruments",
        headers=HEADERS,
        json=body(exchange="XNYS", display_symbol=TAKEN),
    )
    assert response.status_code == 200
    assert response.json()["outcome"] == "symbol_taken_on_feed"

    cur = await probe.execute(
        "SELECT count(*) AS n FROM instrument WHERE exchange = 'XNYS' AND display_symbol = %s",
        (TAKEN,),
    )
    assert (await cur.fetchone())["n"] == 0


@pytest.mark.parametrize(
    ("payload", "outcome"),
    [
        (body(exchange="XSHG", currency="CNY"), "unknown_venue"),
        (body(asset_class="crypto"), "wrong_asset_class"),
        (body(currency="EUR"), "wrong_currency"),
        (body(exchange="XNAS", display_symbol=TAKEN), "already_exists"),
    ],
)
async def test_every_refusal_is_a_200_with_a_token(
    api: httpx.AsyncClient, probe: psycopg.AsyncConnection, payload: dict, outcome: str
):
    """`check_openapi_drift` guards what a handler *declares*, so a branch answered with
    `problem+json` is absent from the schema and arrives at the BFF as `unknown`."""
    response = await api.post("/v1/instruments", headers=HEADERS, json=payload)
    assert response.status_code == 200
    result = response.json()
    assert result["outcome"] == outcome
    assert result["outcome"] in CREATE_OUTCOMES
    assert result["backfill_enqueued"] is False


@pytest.mark.parametrize(
    "payload",
    [
        body(display_symbol="lower case"),
        body(currency="usd"),
        body(display_symbol=""),
        body(src="finnhub_ws"),
        body(provider_symbol="ZZ"),
    ],
    ids=["symbol shape", "currency shape", "empty symbol", "src field", "provider symbol"],
)
async def test_a_malformed_shape_is_a_422_and_not_an_outcome(api: httpx.AsyncClient, payload: dict):
    """The other half of the split. A rule about venues is an answer; a broken client is
    not -- and the last two cases are the ones that matter: `src` and `provider_symbol`
    are derived from the venue, so a body naming either is refused by `extra="forbid"`
    rather than being silently ignored."""
    response = await api.post("/v1/instruments", headers=HEADERS, json=payload)
    assert response.status_code == 422


async def test_a_created_instrument_appears_in_the_catalogue(
    api: httpx.AsyncClient, probe: psycopg.AsyncConnection
):
    """The point of the unit, end to end: Unit 39's transaction form can now reach it."""
    created = await api.post("/v1/instruments", headers=HEADERS, json=body())
    assert created.json()["outcome"] == "created"

    catalogue = await api.get("/v1/instruments", headers=HEADERS)
    symbols = [i["display_symbol"] for i in catalogue.json()["instruments"]]
    assert PROBE in symbols
