"""`/v1/accounts` and its two writes over HTTP, with a real pool.

One claim, and the service-level tests cannot make it: **the two name bounds are two
bounds.** `AccountBody.name` caps at 200 characters and `domain/accounts.NAME_MAX` caps at
60, and they mean different things -- the first refuses a megabyte before any parsing, the
second is the display rule a scope switcher can render. So a name of 61 characters is a
**200 with `invalid_name`** and a name of 201 is a **422**, and only a request that
actually goes through FastAPI's validation can tell them apart. A test that checked one of
the two would pass with the bounds collapsed into one.

The same split `POST /v1/txn` and `POST /v1/instruments` draw: "that is 40 kilobytes" is a
broken client and "that name is taken" is a rule about accounts. `check_openapi_drift`
guards what a handler *declares*, so a branch answered with `problem+json` is absent from
`openapi.json` and reaches the frontend as `unknown`.

These tests **commit**, because the route owns the transaction. So the names carry a prefix
nothing real would use and `_purge` removes them before and after -- before as well,
because a run killed mid-test leaves rows the next one would inherit, and an inherited row
turns a create into an `already_exists` with no explanation.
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
from app.domain.accounts import NAME_MAX
from app.services.accounts import CREATE_OUTCOMES, DEACTIVATE_OUTCOMES
from app.settings import get_settings
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}

# The routes pin `DEMO_USER = 1`, so these rows land beside the seeded three. The prefix is
# what makes them findable again.
PROBE = "ZZPROBE"
DEMO_USER = 1


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Remove every account this suite made.

    No `txn` rows point at them -- these tests never write one -- so a plain delete is
    enough. If that ever changes the delete has to go, because an account that owns
    transactions cannot be removed and the product has no path that would.
    """
    await conn.execute(
        "DELETE FROM account WHERE user_id = %s AND name LIKE %s", (DEMO_USER, f"{PROBE}%")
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
    """The real app on its own pool. `ASGITransport` does not run the lifespan, so the pool
    this endpoint needs is opened here."""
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


def body(**over: object) -> dict[str, object]:
    fields: dict[str, object] = {
        "name": f"{PROBE} main",
        "kind": "brokerage",
        "base_currency": "USD",
    }
    fields.update(over)
    return fields


# -- the two name bounds are two bounds ----------------------------------------


async def test_a_name_past_the_display_bound_is_a_200_with_a_token(api, probe):
    """61 characters. Inside the wire bound, outside the one a switcher can render."""
    response = await api.post(
        "/v1/accounts", json=body(name=PROBE + "x" * NAME_MAX), headers=HEADERS
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["outcome"] == "invalid_name"
    assert payload["outcome"] in CREATE_OUTCOMES
    assert payload["account_id"] is None


async def test_a_name_past_the_wire_bound_is_a_422(api, probe):
    """201 characters, and this is the half that proves the two bounds are two.

    `AccountBody` caps at 200 so a megabyte is refused before any parsing;
    `domain/accounts.NAME_MAX` caps at 60 because a scope switcher has to render it. With
    the bounds collapsed into one, exactly one of these two tests would still pass -- which
    is why both are here.
    """
    response = await api.post("/v1/accounts", json=body(name="x" * 201), headers=HEADERS)

    assert response.status_code == 422
    # And it says which field, or a client cannot act on it.
    assert response.json()["errors"]


async def test_a_body_that_tries_to_create_a_closed_account_is_a_422(api, probe):
    """`extra="forbid"`, so the attempt is refused rather than silently ignored.

    A create that could arrive already closed is a state with no reader and one more branch
    for every consumer; closing is its own route because it is its own decision. A silently
    dropped field would be an account somebody believes they closed.
    """
    response = await api.post("/v1/accounts", json=body(is_active=False), headers=HEADERS)

    assert response.status_code == 422


# -- the closure route ---------------------------------------------------------


async def test_closing_an_account_that_is_not_this_users_is_a_200_with_a_token(api, probe):
    """Not a 404, which would confirm the row exists.

    `store/ledger.account_by_id` carries the user in its `WHERE`, so "no such account" and
    "not yours" are one answer -- and the route answers it with a token rather than a
    status, because the frontend needs a sentence and `check_openapi_drift` only guards
    what the handler declares.
    """
    response = await api.post("/v1/accounts/999000/deactivate", headers=HEADERS)

    assert response.status_code == 200
    payload = response.json()
    assert payload["outcome"] == "unknown_account"
    assert payload["outcome"] in DEACTIVATE_OUTCOMES


async def test_an_id_that_is_not_a_positive_integer_is_a_422(api, probe):
    """The path parameter's own bound, and it is FastAPI's to enforce.

    `ge=1` refuses `0` and a non-numeric segment never matches an `int` at all. Both are
    broken clients rather than rules about accounts, which is the same split the name
    bounds draw one layer up.
    """
    assert (await api.post("/v1/accounts/0/deactivate", headers=HEADERS)).status_code == 422
    assert (await api.post("/v1/accounts/abc/deactivate", headers=HEADERS)).status_code == 422


# -- the round trip ------------------------------------------------------------


async def test_a_create_commits_and_the_panel_read_shows_it(api, probe):
    """Everything else in this suite rolls back by construction, so nothing else proves the
    write survives the route's own transaction ending.

    Read back through `GET /v1/accounts/all` rather than off the connection, because that
    endpoint is the one the panel uses and the claim is that a reader sees what they made.
    """
    created = await api.post("/v1/accounts", json=body(name=f"{PROBE} committed"), headers=HEADERS)
    assert created.status_code == 200
    account_id = created.json()["account_id"]
    assert account_id is not None

    listing = await api.get("/v1/accounts/all", headers=HEADERS)
    assert listing.status_code == 200
    rows = listing.json()["accounts"]
    mine = [row for row in rows if row["account_id"] == account_id]
    assert len(mine) == 1
    assert mine[0]["is_active"] is True

    closed = await api.post(f"/v1/accounts/{account_id}/deactivate", headers=HEADERS)
    assert closed.json()["outcome"] == "deactivated"

    after = await api.get("/v1/accounts/all", headers=HEADERS)
    still = [row for row in after.json()["accounts"] if row["account_id"] == account_id]
    assert still[0]["is_active"] is False
    # And out of the switcher's read, which is the whole reason there are two endpoints.
    scopes = await api.get("/v1/accounts", headers=HEADERS)
    assert account_id not in [row["account_id"] for row in scopes.json()]
