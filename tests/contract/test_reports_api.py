"""The three report endpoints, over the real app against real Postgres.

Block 07 section 2, Block 03 section 5. Two things live here that no unit test can
reach.

**The scope is in the SQL, not in the URL.** This is the first `/v1` resource
addressed by a caller-supplied surrogate id -- `alerts.py` refuses one on purpose,
because resolving a rule key requires a user and so the statement cannot be
written unscoped. A report id can be, which moves the guarantee from the shape of
the route into `store/report.fetch`'s `AND user_id = %s`. `test_gates.py` can see
that the handler takes no `user_id`; only this file can see that a report belonging
to somebody else is refused.

**A refusal is a 200 on two of the routes and a 404 on the third.** That
asymmetry is a decision rather than an oversight, so it is asserted from both
sides.

## Isolation

The endpoint runs on the app's own pool, so it cannot see anything the `conn`
fixture wrote inside its uncommitted transaction. Rows here are therefore
**committed** on a separate connection and deleted in teardown -- the shape
`test_chat_sse.py` established, for the same reason. Deletes are by fixture user
and by a period no scheduled run reaches, never by truncation, because a
developer's own archive is in the same table.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date

import httpx
import psycopg
import pytest
import pytest_asyncio
from psycopg.rows import dict_row

from app.api import main as api_main
from app.api.deps import TOKEN_HEADER
from app.api.v1.reports import DEMO_USER
from app.services.report import FACTS_VERSION
from app.settings import get_settings
from app.store import report as report_store
from app.store.db import close_pool, open_pool
from tests.contract.conftest import target_url
from tests.unit.test_report_render import facts

pytestmark = pytest.mark.asyncio

TOKEN = "contract-internal-token"
HEADERS = {TOKEN_HEADER: TOKEN}

# A month **in the future**, and the tense is the point twice over. Nothing can
# collide with it -- `periods_closed_on` writes only periods that have closed -- so
# nothing this file deletes can be a real archive row. And `list_for_user` is
# `ORDER BY period_start DESC LIMIT 100`, so a fixture in the past falls off page
# one once the archive passes a hundred rows, which at roughly 64 a year is about
# eighteen months away. A future period sorts first for as long as this test exists.
PERIOD_START = date(2030, 1, 1)
PERIOD_END = date(2030, 1, 31)

# The other user, whose report must be unreachable through every route here.
OTHER_USER = 900_004

FACTS = facts(
    period={
        "kind": "monthly",
        "start": PERIOD_START.isoformat(),
        "end": PERIOD_END.isoformat(),
        "calendar": "XNYS",
        "sessions_count": 22,
        "partial": False,
    }
)

NARRATIVE = "The portfolio closed at 205973.05, a time-weighted return of 8.48%."
REGENERATED = "A second version, written later against the same figures."


async def fresh_connection() -> psycopg.AsyncConnection:
    return await psycopg.AsyncConnection.connect(
        target_url(), row_factory=dict_row, autocommit=True
    )


async def _purge(conn: psycopg.AsyncConnection) -> None:
    """Pointer, then narratives, then reports: `delivered_narrative_id` is circular."""
    await conn.execute(
        "UPDATE report SET delivered_narrative_id = NULL "
        "WHERE user_id IN (%s, %s) AND period_start = %s",
        (DEMO_USER, OTHER_USER, PERIOD_START),
    )
    await conn.execute(
        "DELETE FROM report_narrative WHERE report_id IN "
        "(SELECT id FROM report WHERE user_id IN (%s, %s) AND period_start = %s)",
        (DEMO_USER, OTHER_USER, PERIOD_START),
    )
    await conn.execute(
        "DELETE FROM report WHERE user_id IN (%s, %s) AND period_start = %s",
        (DEMO_USER, OTHER_USER, PERIOD_START),
    )
    await conn.execute("DELETE FROM app_user WHERE id = %s", (OTHER_USER,))


class Archive:
    """The ids this file's fixtures created."""

    def __init__(self, mine: int, theirs: int, delivered: int, latest: int) -> None:
        self.mine = mine
        self.theirs = theirs
        self.delivered = delivered
        self.latest = latest


@pytest_asyncio.fixture
async def archive() -> AsyncIterator[Archive]:
    """One published report for the demo user, one for somebody else.

    The published one carries **two** narrative versions, with the delivered
    pointer on the first. That is the only arrangement in which "the endpoint
    returns the delivered narrative" is a claim rather than a coincidence.
    """
    conn = await fresh_connection()
    try:
        await _purge(conn)
        await conn.execute(
            """
            INSERT INTO app_user (id, email, password_hash) VALUES (%s, %s, 'x')
            ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email
            """,
            (OTHER_USER, f"reports-api-{OTHER_USER}@example.test"),
        )
        mine, _ = await report_store.freeze_facts(
            conn,
            user_id=DEMO_USER,
            period_kind="monthly",
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            facts=FACTS,
            facts_version=FACTS_VERSION,
        )
        theirs, _ = await report_store.freeze_facts(
            conn,
            user_id=OTHER_USER,
            period_kind="monthly",
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            facts=FACTS,
            facts_version=FACTS_VERSION,
        )
        delivered = await report_store.append_narrative(
            conn,
            report_id=mine,
            facts_version=FACTS_VERSION,
            prompt_version="report@1",
            model="gemini-3.5-flash",
            narrative=NARRATIVE,
        )
        assert await report_store.publish(
            conn, report_id=mine, narrative_id=delivered
        )
        latest = await report_store.append_narrative(
            conn,
            report_id=mine,
            facts_version=FACTS_VERSION,
            prompt_version="report@1",
            model="gemini-3.5-flash",
            narrative=REGENERATED,
        )
        yield Archive(mine, theirs, delivered, latest)
    finally:
        await _purge(conn)
        await conn.close()


@pytest_asyncio.fixture
async def api(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[httpx.AsyncClient]:
    """The real app on its own pool.

    No Redis. `httpx.ASGITransport` does not run the lifespan, so whatever the
    endpoint needs has to be opened here -- and what this one needs is one
    connection pool, which is worth seeing.
    """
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


def find(payload: dict, report_id: int) -> dict | None:
    return next((r for r in payload["reports"] if r["id"] == report_id), None)


# -- the list --------------------------------------------------------------------


async def test_the_archive_lists_this_users_reports_and_nobody_elses(
    api: httpx.AsyncClient, archive: Archive
):
    """The claim `test_gates.py` cannot make.

    That gate can see the handler takes no `user_id`. It cannot see whether the
    statement behind it carries one, and this resource is the first on the API
    addressed by a surrogate id -- which is exactly the shape where `WHERE id = %s`
    looks complete while being unscoped.
    """
    response = await api.get("/v1/reports", headers=HEADERS)

    assert response.status_code == 200
    payload = response.json()
    assert find(payload, archive.mine) is not None
    assert find(payload, archive.theirs) is None


async def test_an_archive_row_carries_its_coverage_beside_its_return(
    api: httpx.AsyncClient, archive: Archive
):
    """`page-reports.md` calls coverage this page's most important element.

    A list row showing a return without it is the reading that document forbids: a
    figure computed over four of twenty-one days is not a rough figure, it is a
    different one, and the row is where a reader decides whether to open it.
    """
    payload = (await api.get("/v1/reports", headers=HEADERS)).json()
    row = find(payload, archive.mine)

    assert row is not None
    assert row["coverage"] == "0.9091"
    assert row["twr"] == "0.08479618"
    assert row["narrative_available"] is True
    assert row["status"] == "published"
    assert payload["base_currency"] == "USD"


async def test_an_unknown_period_kind_is_refused_rather_than_answered_as_empty(
    api: httpx.AsyncClient
):
    """An empty archive and a typo are two answers and only one is about the data.

    `store/report.list_for_user` compares `kind` to a column with a CHECK on it, so
    an unvalidated value returns `[]` -- which reads as "you have no quarterly
    reports" and sends nobody anywhere.
    """
    assert (await api.get("/v1/reports?kind=quarterly", headers=HEADERS)).status_code == 422
    assert (await api.get("/v1/reports?kind=weekly", headers=HEADERS)).status_code == 200


# -- one report ------------------------------------------------------------------


async def test_a_report_arrives_with_its_whole_facts_tree(
    api: httpx.AsyncClient, archive: Archive
):
    """The check a top-level key set would pass while the document arrived hollow.

    FastAPI drops whatever the declared type does not name. `ReportOut.facts` is
    declared as `FactsV1`, thirteen sections deep, and this is where that
    declaration is worth something: over the wire, through Pydantic, not in a
    `get_type_hints` call.
    """
    payload = (await api.get(f"/v1/reports/{archive.mine}", headers=HEADERS)).json()

    assert payload["available"] is True
    assert set(payload["facts"]) == set(FACTS)
    assert payload["facts"]["pnl"]["total"] == FACTS["pnl"]["total"]
    assert payload["facts"]["value"]["mwr"] == {
        "available": False,
        "reason": "not_implemented",
    }
    assert payload["facts"]["attribution"][0]["return"] == "0.24583132"


async def test_a_document_written_before_a_minor_bump_still_serializes(
    api: httpx.AsyncClient, archive: Archive
):
    """The thing a minor bump has to mean structurally, and it is not a convention.

    `report.facts` is frozen, so a document written under 1.0.0 will never gain
    `data_quality.covered_sessions` -- and FastAPI validates a response against the
    declared type and rejects what does not fit. A required key there type-checks
    perfectly, passes every unit test, and then answers **500** for every report the
    archive already holds. That is what happened the first time that field shipped:
    the page said the API could not be read, on eight real reports.

    So the field is `NotRequired`, and this is the test that says so from outside.
    Only a real serialization can: `get_type_hints` reports the annotation either
    way, and the fixture builder has no reason to omit a key.
    """
    older = dict(FACTS)
    quality = dict(older["data_quality"])
    quality.pop("covered_sessions", None)
    older["data_quality"] = quality

    conn = await fresh_connection()
    try:
        legacy, _ = await report_store.freeze_facts(
            conn,
            user_id=DEMO_USER,
            period_kind="weekly",
            period_start=PERIOD_START,
            period_end=PERIOD_END,
            facts=older,
            facts_version="1.0.0",
        )
        detail = await api.get(f"/v1/reports/{legacy}", headers=HEADERS)
        listing = await api.get("/v1/reports", headers=HEADERS)

        assert detail.status_code == 200, detail.text[:300]
        assert "covered_sessions" not in detail.json()["facts"]["data_quality"]
        # And it is still comparable: `_summary` checks the **major** version, so
        # the headline figures are stated rather than refused.
        assert listing.status_code == 200
        row = find(listing.json(), legacy)
        assert row is not None
        assert row["coverage"] == "0.9091"
    finally:
        await conn.execute(
            "DELETE FROM report WHERE user_id = %s AND period_kind = 'weekly' "
            "AND period_start = %s",
            (DEMO_USER, PERIOD_START),
        )
        await conn.close()


async def test_the_narrative_returned_is_the_one_that_was_delivered(
    api: httpx.AsyncClient, archive: Archive
):
    """Not the newest. This report has two versions and the pointer is on the first.

    `report_narrative` is append-only so regeneration adds a version, and
    `delivered_narrative_id` is the control in an A/B comparison -- if the endpoint
    served the latest, "the report you actually read" would change every time
    somebody re-ran the job, with nothing recording that it had.
    """
    payload = (await api.get(f"/v1/reports/{archive.mine}", headers=HEADERS)).json()

    assert payload["narrative"]["version"] == 1
    assert payload["narrative"]["text"] == NARRATIVE
    assert payload["narrative"]["prompt_version"] == "report@1"
    assert REGENERATED not in payload["narrative"]["text"]


async def test_somebody_elses_report_is_a_200_with_a_token(
    api: httpx.AsyncClient, archive: Archive
):
    """A refusal, and it is the same shape as an id that never existed.

    Deliberately indistinguishable: telling "not yours" from "no such report" would
    turn the endpoint into a way of counting somebody else's archive. And it is a
    200 rather than a 404 for the reason Unit 17 settled -- `check_openapi_drift`
    guards what a handler declares, so a branch living in a `problem+json` body is
    absent from `openapi.json` and reaches the BFF as `unknown`.
    """
    theirs = (await api.get(f"/v1/reports/{archive.theirs}", headers=HEADERS)).json()
    never = (await api.get("/v1/reports/999999999", headers=HEADERS)).json()

    for payload in (theirs, never):
        assert payload["available"] is False
        assert payload["unavailable_kind"] == "unknown_report"
        assert payload["report"] is None
        assert payload["facts"] is None
        assert payload["narrative"] is None
    assert theirs["unavailable_reason"] != ""


# -- the file --------------------------------------------------------------------


async def test_the_csv_is_a_file_a_browser_will_save(
    api: httpx.AsyncClient, archive: Archive
):
    """Rendered in FastAPI rather than in the BFF, so the serializer has a Python
    test. The route handler in front of it adds a token and nothing else."""
    response = await api.get(f"/v1/reports/{archive.mine}/csv", headers=HEADERS)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    # The period, not the id: a folder of downloads sorted by name is what a person
    # actually does with these.
    assert "report-monthly-2030-01-01.csv" in response.headers["content-disposition"]
    assert response.text.startswith("section,field,value,unavailable_reason\r\n")


async def test_the_csv_route_is_the_one_place_a_refusal_is_a_404(
    api: httpx.AsyncClient, archive: Archive
):
    """The asymmetry, asserted from both sides so it reads as a decision.

    A spreadsheet renders no token, and there is no four-column arrangement of
    "this report does not exist" that a reader would rather have than a status
    code. The JSON routes keep the 200 because a page has to tell causes apart
    without reading English prose.
    """
    mine = await api.get(f"/v1/reports/{archive.mine}", headers=HEADERS)
    theirs = await api.get(f"/v1/reports/{archive.theirs}/csv", headers=HEADERS)

    assert mine.status_code == 200
    assert theirs.status_code == 404
    assert theirs.headers["content-type"].startswith("application/problem+json")


async def test_every_route_needs_the_internal_token(
    api: httpx.AsyncClient, archive: Archive
):
    """The router-level dependency, checked on all three rather than on one.

    A route added without it would be the only unauthenticated way to read a
    portfolio, and it would look exactly like the others in the file.
    """
    for path in (
        "/v1/reports",
        f"/v1/reports/{archive.mine}",
        f"/v1/reports/{archive.mine}/csv",
    ):
        assert (await api.get(path)).status_code == 401, path
