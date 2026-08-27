"""The report archive: the list, one document, and the same document as a file.

Three endpoints and all three are reads. This resource has no write, which is a
property of what it is: a report is written by a job on a schedule, and the only thing
a person can do to one is take a copy away.

**An id here, where an alert refuses one.** Resolving a rule key requires a user, so an
alert's scope is in the statement or the statement does not run. `report` is the
opposite case: it has a `bigserial`, its natural key is three path segments nobody wants
to type, and every read goes through `store/report.fetch`, whose
`WHERE id = %s AND user_id = %s` puts the scope back. A test points this endpoint at
another user's report.

**The refusal is a 200**, with a token from `REPORT_UNAVAILABLE_KINDS`, because a branch
answered with `problem+json` is absent from `openapi.json` and reaches a client as
`unknown`. The CSV route is the exception: there is no four-column shape meaning "this
report does not exist" and a spreadsheet renders no token, so it raises the framework's
own 404, already RFC 9457 through `api/main.py`.

**`DEMO_USER`**, as everywhere else on this API.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import PlainTextResponse

from app.api.deps import require_internal_token
from app.domain.report_period import PERIOD_KINDS
from app.services.report import (
    ReportListOut,
    ReportOut,
    facts_csv,
    get_report,
    list_reports,
)
from app.store import report as report_store
from app.store.db import get_pool

router = APIRouter(prefix="/v1", tags=["reports"], dependencies=[Depends(require_internal_token)])

# Seeded by migration 012, and the only user these endpoints may answer for.
DEMO_USER = 1

# How many archive rows one read returns. A weekly plus a monthly report is about
# 64 rows a year, so this is years of history in one page and a cursor would be
# scaffolding for a scale this resource cannot reach.
LIST_LIMIT = 100

_REPORT_ID = Path(description="The report's id, as given in the list.", ge=1)


@router.get("/reports", summary="Every report this user has, newest period first")
async def reports(
    kind: Annotated[str | None, Query(description="weekly or monthly")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = LIST_LIMIT,
) -> ReportListOut:
    """The archive.

    `kind` is validated here rather than passed through, because
    `store/report.list_for_user` compares it to a column with a CHECK on it: an
    unknown value would return an empty list, which reads as "you have no monthly
    reports" rather than as "that is not a period kind". An empty archive and a
    typo are two different answers and only one of them is about the data.
    """
    if kind is not None and kind not in PERIOD_KINDS:
        raise HTTPException(
            status_code=422, detail=f"kind must be one of {list(PERIOD_KINDS)}"
        )
    pool = get_pool()
    async with pool.connection() as conn:
        return await list_reports(conn, user_id=DEMO_USER, period_kind=kind, limit=limit)


@router.get("/reports/{report_id}", summary="One report: its figures and its prose")
async def report(report_id: Annotated[int, _REPORT_ID]) -> ReportOut:
    """The frozen document, plus the narrative version a reader was actually given.

    Not the newest narrative. `report_narrative` is append-only, so regenerating
    prose against one set of figures adds a version; `delivered_narrative_id` names
    the one that was delivered and is what makes an A/B comparison mean anything.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        return await get_report(conn, user_id=DEMO_USER, report_id=report_id)


@router.get(
    "/reports/{report_id}/csv",
    summary="The same report as a four-column file",
    response_class=PlainTextResponse,
    responses={200: {"content": {"text/csv": {}}}},
)
async def report_csv(report_id: Annotated[int, _REPORT_ID]) -> PlainTextResponse:
    """The frozen document as a file, at full precision.

    Rendered in Python rather than in the BFF, so the serializer has a test that
    does not need a browser. The Next route handler in front of it only adds the
    internal token and a `Content-Disposition`.

    The filename carries the period rather than the id, because a folder of
    downloads sorted by name is the thing a person actually does with these.
    """
    pool = get_pool()
    async with pool.connection() as conn:
        stored = await report_store.fetch(conn, user_id=DEMO_USER, report_id=report_id)
    if stored is None:
        # The one place on this resource that is not a 200 with a token. A
        # spreadsheet renders no token, and there is no four-column arrangement of
        # "this report does not exist" that a reader would rather have than a 404.
        raise HTTPException(status_code=404, detail=f"no report {report_id}")

    name = f"report-{stored.period_kind}-{stored.period_start.isoformat()}.csv"
    return PlainTextResponse(
        facts_csv(stored),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
