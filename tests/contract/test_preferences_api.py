"""The three preference endpoints, over the real app against real Postgres.

Block 07 section 3, `docs/blocks-frontend/page-settings.md`. What lives here rather
than in `test_preferences.py` is everything that is a property of the **route**: the
body contract, the framework's own refusals, and the round trip a page makes.

## This file writes to the demo user, and puts it back

Every other contract file in this project isolates with a private `FIXTURE_USER`.
These endpoints hard-code `DEMO_USER = 1` -- that is the data boundary, and taking a
user id from a caller to make a test easier is precisely the change section 6
forbids. So the isolation has to be temporal instead: snapshot the demo user's
preference rows, run, then delete what was written and restore what was moved.

That is more fragile than a private user and it is the honest trade. The alternative
is a `user_id` query parameter that exists for tests, which is how a boundary becomes
something a reviewer has to notice.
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
from app.api.v1.preferences import DEMO_USER
from app.domain import preferences as prefs
from app.settings import get_settings
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}


async def fresh_connection() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )


@pytest_asyncio.fixture(autouse=True)
async def restored() -> AsyncIterator[None]:
    """Put the demo user's preferences back exactly as they were.

    Three columns are restored and not just `status`, because a test that supersedes
    a row moves two of them and one that renders a card moves the third. Restoring
    `status` alone would leave a `superseded_by_id` pointing at a deleted row, which
    the foreign key would refuse -- loudly, in the *next* run, from a fixture rather
    than from a test.
    """
    conn = await fresh_connection()
    cur = await conn.execute(
        "SELECT id, status, superseded_by_id, seen_at FROM user_preference "
        "WHERE user_id = %s",
        (DEMO_USER,),
    )
    before = list(await cur.fetchall())
    try:
        yield
    finally:
        ids = [row["id"] for row in before]
        # The new rows first: an old row's `superseded_by_id` points at one of them.
        await conn.execute(
            "UPDATE user_preference SET superseded_by_id = NULL WHERE user_id = %s",
            (DEMO_USER,),
        )
        await conn.execute(
            "DELETE FROM user_preference WHERE user_id = %s AND NOT (id = ANY(%s))",
            (DEMO_USER, ids),
        )
        for row in before:
            await conn.execute(
                "UPDATE user_preference SET status = %s, superseded_by_id = %s, "
                "seen_at = %s WHERE id = %s",
                (row["status"], row["superseded_by_id"], row["seen_at"], row["id"]),
            )
        await conn.close()


@pytest_asyncio.fixture
async def api(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    """The real app on its own pool. `ASGITransport` runs no lifespan, so the pool
    is opened here -- the shape `test_reports_api.py` established."""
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


async def test_the_read_answers_for_every_key_this_build_knows(api: httpx.AsyncClient):
    """One card per `pref_key`, in the closed tuple's order rather than the table's.

    The order matters more than it looks: `set_from_form` writes a **new row** with a
    new id, so an ordering derived from the data would move a card the moment somebody
    changed it -- under the cursor of the person who just changed it.
    """
    response = await api.get("/v1/preferences", headers=HEADERS)

    assert response.status_code == 200
    payload = response.json()
    shown_keys = [p["key"] for p in payload["preferences"]]
    # Every key is accounted for exactly once, as a card or as an absence -- and the
    # cards are a **subsequence** of the closed tuple, which is the ordering claim.
    assert sorted(shown_keys + payload["missing"]) == sorted(prefs.PREF_KEYS)
    assert shown_keys == [k for k in prefs.PREF_KEYS if k in shown_keys]
    for shown in payload["preferences"]:
        assert shown["tier"] in prefs.TIERS
        assert shown["kind"] in {"choice", "list", "text"}


async def test_a_write_is_visible_to_the_next_read(api: httpx.AsyncClient):
    """The round trip a page makes, and the only test that exercises the whole of it:
    route, body model, normaliser, supersede, re-read, tier."""
    written = await api.put(
        "/v1/preferences/risk_tolerance", headers=HEADERS, json={"value": "conservative"}
    )
    read = await api.get("/v1/preferences", headers=HEADERS)

    assert written.status_code == 200
    assert written.json()["outcome"] == "updated"
    assert written.json()["preference"]["tier"] == prefs.FORM_ACTIVE
    shown = next(
        p for p in read.json()["preferences"] if p["key"] == "risk_tolerance"
    )
    assert shown["value"] == "conservative"
    assert shown["attributable"] is True


async def test_both_refusals_come_back_as_two_hundred_with_a_token(
    api: httpx.AsyncClient,
):
    """A `problem+json` body would be absent from `openapi.json` and would reach the
    BFF as `unknown`, and the page would be telling causes apart by reading English."""
    bad_value = await api.put(
        "/v1/preferences/horizon", headers=HEADERS, json={"value": "someday"}
    )
    bad_key = await api.put(
        "/v1/preferences/favourite_colour", headers=HEADERS, json={"value": "blue"}
    )

    assert (bad_value.status_code, bad_key.status_code) == (200, 200)
    assert bad_value.json()["outcome"] == "invalid_value"
    assert bad_key.json()["outcome"] == "unknown_key"
    assert {bad_value.json()["outcome"], bad_key.json()["outcome"]} <= set(
        prefs.WRITE_OUTCOMES
    )


async def test_an_unknown_body_field_is_refused_rather_than_ignored(
    api: httpx.AsyncClient,
):
    """`extra="forbid"`, for the reason every job payload has it: a body is a contract
    between a deployed frontend and a deployed API, and a silently ignored field is a
    setting somebody believes they saved."""
    response = await api.put(
        "/v1/preferences/goals",
        headers=HEADERS,
        json={"value": "retire at 60", "strength": "stated"},
    )

    assert response.status_code == 422


async def test_a_body_too_large_to_be_a_preference_never_reaches_the_normaliser(
    api: httpx.AsyncClient,
):
    """The one bound that is the framework's rather than `domain/`'s, and the split is
    deliberate: a value slightly too long is a rule about preferences and answers
    `invalid_value`, while a megabyte of text is not a preference somebody typed."""
    response = await api.put(
        "/v1/preferences/goals",
        headers=HEADERS,
        json={"value": "x" * (prefs.MAX_GOALS_LENGTH * 4 + 1)},
    )

    assert response.status_code == 422


async def test_rendering_a_card_is_what_records_it_as_seen(api: httpx.AsyncClient):
    """The producer of two of Block 02's five tiers, and the reason
    `docs/blocks/06-frontend.md` calls this page non-optional.

    The read comes first and the page renders from it, so the first visit shows the
    forbidden tier -- which is `page-settings.md` section 3's ordering, asserted here
    because it is the difference between a page that displays that tier and a page on
    which it is unreachable.
    """
    conn = await fresh_connection()
    # Whatever the developer's own stack has done to this user, start from never
    # seen -- the `restored` fixture puts the real timestamps back afterwards.
    await conn.execute(
        "UPDATE user_preference SET seen_at = NULL WHERE user_id = %s AND source = %s",
        (DEMO_USER, "default"),
    )
    await conn.close()

    before = await api.get("/v1/preferences", headers=HEADERS)
    defaults = [
        p["key"] for p in before.json()["preferences"] if p["source"] == "default"
    ]
    marked = await api.post(
        "/v1/preferences/seen", headers=HEADERS, json={"keys": defaults}
    )
    after = await api.get("/v1/preferences", headers=HEADERS)

    assert marked.status_code == 200
    assert {p["tier"] for p in before.json()["preferences"] if p["source"] == "default"} == {
        prefs.DEFAULT_UNSEEN
    }
    assert marked.json() == {"marked": len(defaults)}
    seen = {p["key"]: p["seen_at"] for p in after.json()["preferences"]}
    assert all(seen[key] is not None for key in defaults)
    # Still not attributable. Silence is not assent, and this is the endpoint most
    # likely to be mistaken for a confirmation.
    for shown in after.json()["preferences"]:
        if shown["source"] == "default":
            assert shown["tier"] == prefs.DEFAULT_SEEN
            assert shown["attributable"] is False


async def test_a_key_the_page_invented_is_dropped_rather_than_refused(
    api: httpx.AsyncClient,
):
    """The caller is a page reporting what it rendered. A page that rendered something
    this build does not know has a display problem, not a write to refuse -- and the
    statement would match nothing in any case, so refusing turns a no-op into an
    error."""
    response = await api.post(
        "/v1/preferences/seen", headers=HEADERS, json={"keys": ["favourite_colour"]}
    )

    assert response.status_code == 200
    assert response.json() == {"marked": 0}


async def test_every_route_here_needs_the_internal_token(api: httpx.AsyncClient):
    """The write especially. `require_internal_token` is a router dependency rather
    than a per-route one, so this asserts the router was assembled correctly rather
    than that three decorators were remembered."""
    for response in (
        await api.get("/v1/preferences"),
        await api.put("/v1/preferences/goals", json={"value": "x"}),
        await api.post("/v1/preferences/seen", json={"keys": []}),
    ):
        assert response.status_code == 401
