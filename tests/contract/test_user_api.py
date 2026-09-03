"""`/v1/user/contact` over HTTP, with a real pool.

The first write `app_user` has ever had. Three claims the pure tests cannot make, all
about what happens at the edge of a transaction the service does not own.

**A refusal is a 200 with a token**, not a 422. Only a malformed *shape* is a 422, and
`check_openapi_drift` guards what a handler declares -- so a branch answered with
`problem+json` would be absent from `openapi.json` and reach the frontend as `unknown`.

**`unchanged` really writes nothing**, which is what makes `PUT` idempotent by
construction rather than by claim. Observing that needs the row before and after.

**A write really commits.** Everything else in this suite rolls back by construction, so
nothing else proves it survives the response. This one restores the seed address
afterwards instead, and does it in a `finally`: a run killed mid-test would otherwise
leave the development user addressed somewhere else, and every later mail with it.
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
from app.api.v1.user import DEMO_USER
from app.domain.contact import INVALID_EMAIL
from app.services.user import CONTACT_OUTCOMES, UNCHANGED, UPDATED
from app.settings import get_settings
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}

PROBE = "contract-probe@example.com"


@pytest_asyncio.fixture
async def seeded_email(db_available: bool) -> AsyncIterator[str]:
    """The address as the seed left it, restored however the test ends.

    Read rather than assumed to be `dev@localhost`: this fixture must put back what was
    actually there, not what a migration once wrote, or a developer who changed their own
    address would have it reverted by running the suite.
    """
    conn = await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )
    cur = await conn.execute("SELECT email FROM app_user WHERE id = %s", (DEMO_USER,))
    row = await cur.fetchone()
    assert row is not None, "the seed migration has not been applied"
    original = row["email"]
    try:
        yield original
    finally:
        await conn.execute(
            "UPDATE app_user SET email = %s WHERE id = %s", (original, DEMO_USER)
        )
        await conn.close()


@pytest_asyncio.fixture
async def api(
    monkeypatch: pytest.MonkeyPatch, db_available: bool
) -> AsyncIterator[httpx.AsyncClient]:
    """The real app on its own pool. `ASGITransport` does not run the lifespan."""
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


async def test_the_read_answers_the_address_the_mail_path_would_use(
    api: httpx.AsyncClient, seeded_email: str
):
    response = await api.get("/v1/user/contact", headers=HEADERS)
    assert response.status_code == 200
    assert response.json() == {"email": seeded_email}


async def test_a_write_commits_and_the_next_read_sees_it(
    api: httpx.AsyncClient, seeded_email: str
):
    """The claim nothing else in this suite makes, because everything else rolls back."""
    written = await api.put("/v1/user/contact", headers=HEADERS, json={"email": PROBE})
    assert written.status_code == 200
    assert written.json() == {"outcome": UPDATED, "contact": {"email": PROBE}}

    # A second connection, not the one that wrote: the point is that it survived the
    # response rather than that it is visible inside a transaction.
    read = await api.get("/v1/user/contact", headers=HEADERS)
    assert read.json() == {"email": PROBE}


async def test_resubmitting_the_stored_address_writes_nothing(
    api: httpx.AsyncClient, seeded_email: str
):
    """`unchanged` is the whole of this endpoint's idempotency, and it is observable.

    A reload that re-posts the form must not read as a change. Checked against the row
    rather than against the token, because the token is what would be wrong if the write
    happened anyway.
    """
    await api.put("/v1/user/contact", headers=HEADERS, json={"email": PROBE})

    conn = await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )
    try:
        cur = await conn.execute("SELECT xmin FROM app_user WHERE id = %s", (DEMO_USER,))
        row = await cur.fetchone()
        assert row is not None
        before = row["xmin"]

        again = await api.put("/v1/user/contact", headers=HEADERS, json={"email": PROBE})
        assert again.json() == {"outcome": UNCHANGED, "contact": {"email": PROBE}}

        cur = await conn.execute("SELECT xmin FROM app_user WHERE id = %s", (DEMO_USER,))
        row = await cur.fetchone()
        assert row is not None
        # `xmin` is the transaction that last wrote the row. Unchanged means no `UPDATE`
        # ran at all -- an assertion on the value alone would pass for a write that
        # stored the same string.
        assert row["xmin"] == before
    finally:
        await conn.close()


async def test_whitespace_is_trimmed_before_it_is_stored(
    api: httpx.AsyncClient, seeded_email: str
):
    """And the trimmed form is what `unchanged` compares against on the next submit."""
    first = await api.put(
        "/v1/user/contact", headers=HEADERS, json={"email": f"  {PROBE}  "}
    )
    assert first.json() == {"outcome": UPDATED, "contact": {"email": PROBE}}

    again = await api.put("/v1/user/contact", headers=HEADERS, json={"email": PROBE})
    assert again.json()["outcome"] == UNCHANGED


async def test_a_bad_address_is_a_200_with_a_token_and_changes_nothing(
    api: httpx.AsyncClient, seeded_email: str
):
    response = await api.put("/v1/user/contact", headers=HEADERS, json={"email": "nobody"})
    assert response.status_code == 200
    assert response.json() == {"outcome": INVALID_EMAIL, "contact": None}
    assert response.json()["outcome"] in CONTACT_OUTCOMES

    read = await api.get("/v1/user/contact", headers=HEADERS)
    assert read.json() == {"email": seeded_email}


async def test_an_undeclared_field_is_the_one_thing_that_is_a_422(
    api: httpx.AsyncClient, seeded_email: str
):
    """`extra="forbid"`, so a deployed frontend sending a field this build does not know
    is told, rather than having it silently dropped into a setting nobody saved."""
    response = await api.put(
        "/v1/user/contact",
        headers=HEADERS,
        json={"email": PROBE, "verified": True},
    )
    assert response.status_code == 422


async def test_the_endpoint_needs_the_internal_token(
    api: httpx.AsyncClient, seeded_email: str
):
    """It reads and writes personal data, so it is not the route to be relaxed about."""
    assert (await api.get("/v1/user/contact")).status_code == 401
    assert (await api.put("/v1/user/contact", json={"email": PROBE})).status_code == 401
