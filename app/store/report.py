"""`report` rows: freeze the facts, read them back.

Two write-once guarantees live here and nowhere else, because there is no CHECK
and no trigger behind either of them (Block 02 section 9 says so explicitly --
"application layer, one write path, not a trigger"). That makes this module the
whole of the constraint, and it makes a second writer the thing that breaks it:
anything creating a `report` row must come through `freeze_facts` rather than
issuing its own INSERT.

## `facts` is immutable from `facts_ready`

The sole precondition for A/B validity. Two narratives written against one set of
figures can be compared; two written against figures that quietly changed
underneath them cannot, and nothing about the second case looks different from
the first.

So the freeze is expressed as a `WHERE` clause on an upsert rather than as a
read-then-write. Two workers running the same period concurrently is not
hypothetical -- the catch-up window means a recovering queue can hold several
`agent_report` jobs at once -- and a read-then-write races there, with the loser
overwriting a document somebody may already have been sent.

`pending` and `failed` rows **are** overwritten, and that is not an exception to
the rule: the freeze point is `facts_ready`, not row creation. A period that
failed to compute has nothing anybody could have read.

## `delivered_narrative_id` is the report you actually read

The second guarantee, and it is not the same claim as "the newest narrative".
`report_narrative` is append-only, so regenerating prose against one frozen set of
figures adds a version rather than replacing one -- that is the A/B view. What
makes the comparison mean anything is that one of those versions is the one that
reached a reader, and it cannot move afterwards. `publish` is therefore a
compare-and-set on `IS NULL` whose **return has to be acted on**, the same shape
as `outbox.attach_narrative`, and for the same underlying reason: a thing that has
already been sent is not editable.

## What a failure writes

`facts` is `jsonb NOT NULL`, so "a failed report" and "no report row" are not
interchangeable and the caller has to choose deliberately. The rule this codebase
follows: a period whose *frame* is unknowable gets no row at all, because an
archive entry that cannot say which period it describes is worse than a gap; a
period that is knowable but partly unstatable gets a row, with each unstatable
section carrying its own reason token. The difference is an archive with holes
against an archive with lies.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb

# `report.status`, the closed set migration 008 CHECKs. Restated so application
# code has a name for each rather than four string literals, and so a reader meets
# the four meanings in one place.
#
#   pending      the row exists and the figures are still being computed
#   facts_ready  the numbers are final. **Not a failure** -- Block 02 section 9
#                calls this the report's core value, with the narrative an
#                increment on top of it
#   published    a narrative was written, verified, and delivered
#   failed       the figures could not be computed; the reason is in the facts
REPORT_STATUSES: tuple[str, ...] = ("pending", "facts_ready", "published", "failed")

# The statuses `freeze_facts` is allowed to overwrite. Everything else is frozen.
_OVERWRITABLE: tuple[str, ...] = ("pending", "failed")
# Rendered rather than interpolating the tuple directly: a one-element tuple's
# `repr` carries a trailing comma, which is a syntax error in SQL and would only
# appear the day somebody narrowed this set.
_OVERWRITABLE_SQL = ", ".join(f"'{status}'" for status in _OVERWRITABLE)


@dataclass(frozen=True, slots=True)
class StoredReport:
    """One `report` row as a reader meets it.

    `facts` comes back as the parsed mapping rather than as text, because every
    consumer wants the structure -- the renderer, the API and the `prev_period`
    read alike. `delivered_narrative_id` is carried even though this unit never
    sets it, since a reader deciding whether to show prose needs to know whether
    there is any.
    """

    id: int
    user_id: int
    period_kind: str
    period_start: date
    period_end: date
    facts: Mapping[str, Any]
    facts_version: str
    status: str
    delivered_narrative_id: int | None
    published_at: datetime | None
    created_at: datetime


def _row(row: Mapping[str, Any]) -> StoredReport:
    return StoredReport(
        id=row["id"],
        user_id=row["user_id"],
        period_kind=row["period_kind"],
        period_start=row["period_start"],
        period_end=row["period_end"],
        facts=row["facts"],
        facts_version=row["facts_version"],
        status=row["status"],
        delivered_narrative_id=row["delivered_narrative_id"],
        published_at=row["published_at"],
        created_at=row["created_at"],
    )


_COLUMNS = """
    id, user_id, period_kind, period_start, period_end, facts, facts_version,
    status, delivered_narrative_id, published_at, created_at
"""


async def freeze_facts(
    conn: AsyncConnection,
    *,
    user_id: int,
    period_kind: str,
    period_start: date,
    period_end: date,
    facts: Mapping[str, Any],
    facts_version: str,
    status: str = "facts_ready",
) -> tuple[int, bool]:
    """Write this period's figures. Returns `(report_id, wrote)`.

    `wrote` is False when the row was already frozen, which is the ordinary answer
    on a catch-up run and is logged rather than raised. It is a return value and
    not a silent no-op because the caller decides what to do next: an
    already-frozen report does not need a narrative job enqueued behind it.

    One statement, so two workers cannot both believe they created the row. The
    `WHERE` on the `DO UPDATE` is the freeze; without it this would be an ordinary
    upsert and the immutability rule would exist only in prose.
    """
    if status not in REPORT_STATUSES:
        raise ValueError(f"unknown report status {status!r}; expected one of {REPORT_STATUSES}")

    cur = await conn.execute(
        f"""
        INSERT INTO report (user_id, period_kind, period_start, period_end,
                            facts, facts_version, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (user_id, period_kind, period_start) DO UPDATE
           SET facts = EXCLUDED.facts,
               facts_version = EXCLUDED.facts_version,
               period_end = EXCLUDED.period_end,
               status = EXCLUDED.status
         WHERE report.status IN ({_OVERWRITABLE_SQL})
        RETURNING id
        """,
        (user_id, period_kind, period_start, period_end, Jsonb(facts), facts_version, status),
    )
    row = await cur.fetchone()
    if row is not None:
        return row["id"], True

    # No row came back, so the conflict target matched and the freeze refused the
    # update. The row exists; read its id so the caller has something to log.
    existing = await by_period(
        conn, user_id=user_id, period_kind=period_kind, period_start=period_start
    )
    if existing is None:  # pragma: no cover - only reachable if the row vanished mid-statement
        raise RuntimeError(
            f"report ({user_id}, {period_kind}, {period_start}) neither inserted nor found"
        )
    return existing.id, False


async def by_period(
    conn: AsyncConnection, *, user_id: int, period_kind: str, period_start: date
) -> StoredReport | None:
    """One report by its natural key.

    Addressed by the key the table is unique on rather than by a surrogate id, for
    the reason `store/alerts.current_rules` gives about rules: a caller holding
    only a period **cannot** resolve it without saying whose it is, so the user
    scope is enforced by the statement instead of remembered by the caller.
    """
    cur = await conn.execute(
        f"SELECT {_COLUMNS} FROM report "
        "WHERE user_id = %s AND period_kind = %s AND period_start = %s",
        (user_id, period_kind, period_start),
    )
    row = await cur.fetchone()
    return _row(row) if row else None


async def fetch(conn: AsyncConnection, *, user_id: int, report_id: int) -> StoredReport | None:
    """One report by id, still scoped by user.

    The `user_id` is in the statement even though the id identifies the row. Same
    rule as everywhere else here: an unscoped `WHERE id = %s` looks complete while
    being unscoped, and this table holds a description of somebody's portfolio.
    """
    cur = await conn.execute(
        f"SELECT {_COLUMNS} FROM report WHERE id = %s AND user_id = %s",
        (report_id, user_id),
    )
    row = await cur.fetchone()
    return _row(row) if row else None


async def list_for_user(
    conn: AsyncConnection, *, user_id: int, period_kind: str | None = None, limit: int = 100
) -> list[StoredReport]:
    """This user's reports, newest period first.

    Newest first because an archive is read from the top, and bounded because
    nothing prunes this table -- twelve monthly reports a year plus fifty-two
    weekly ones reaches four figures inside a decade, and a page that grows without
    limit is a page that eventually times out rather than one that eventually
    scrolls.
    """
    cur = await conn.execute(
        f"""
        SELECT {_COLUMNS} FROM report
        WHERE user_id = %s AND (%s::text IS NULL OR period_kind = %s)
        ORDER BY period_start DESC, period_kind
        LIMIT %s
        """,
        (user_id, period_kind, period_kind, limit),
    )
    return [_row(row) for row in await cur.fetchall()]


# -- the narrative, and the second write-once guarantee -------------------------


@dataclass(frozen=True, slots=True)
class StoredNarrative:
    """One `report_narrative` row.

    `report_narrative` is on `ARCHITECTURE.md` section 6's append-only list, so
    there is no update path here and no `text` setter. A regenerated narrative is
    a new `version`, and which one was actually sent is `report.delivered_narrative_id`
    -- two facts that a single mutable column would have collapsed into one.
    """

    id: int
    report_id: int
    version: int
    facts_version: str
    prompt_version: str
    skillset_version: str | None
    model: str
    narrative: str
    agent_run_id: int | None
    created_at: datetime


async def append_narrative(
    conn: AsyncConnection,
    *,
    report_id: int,
    facts_version: str,
    prompt_version: str,
    model: str,
    narrative: str,
    agent_run_id: int | None = None,
    skillset_version: str | None = None,
) -> int:
    """Write a narrative at the next version. Returns its id.

    The version is chosen inside the statement rather than read and incremented,
    for the reason `freeze_facts` gives about its own `WHERE` clause: two workers
    can hold the same report. `UNIQUE (report_id, version)` is what makes the loser
    fail loudly instead of silently overwriting, and a subselect keeps the read and
    the write in one statement so there is no window between them.

    `narrative` is `text NOT NULL`, and that does useful work: a withheld paragraph
    writes **no row at all**. So "the model produced nothing publishable" is an
    absence rather than an empty string, and a report in that state is exactly
    `facts_ready` with zero narratives -- the shape Block 07 section 2.6 describes,
    enforced by the schema rather than by a convention somebody has to remember.

    `skillset_version` is left NULL by every caller today. The `portfolio-review`
    skill is Block 05 and unbuilt, so the column records a real absence rather than
    a value nobody set.
    """
    if not narrative.strip():
        raise ValueError("refusing to store an empty narrative; withhold it instead")
    row = await (
        await conn.execute(
            """
            INSERT INTO report_narrative (
              report_id, version, facts_version, prompt_version, skillset_version,
              model, narrative, agent_run_id
            )
            VALUES (
              %s,
              (SELECT coalesce(max(version), 0) + 1
                 FROM report_narrative WHERE report_id = %s),
              %s, %s, %s, %s, %s, %s
            )
            RETURNING id
            """,
            (
                report_id,
                report_id,
                facts_version,
                prompt_version,
                skillset_version,
                model,
                narrative,
                agent_run_id,
            ),
        )
    ).fetchone()
    if row is None:  # pragma: no cover -- RETURNING on a successful INSERT
        raise RuntimeError(f"insert of a narrative for report {report_id} returned nothing")
    return int(row["id"])


async def publish(conn: AsyncConnection, *, report_id: int, narrative_id: int) -> bool:
    """Point a report at the narrative that was actually delivered. Compare-and-set.

    Returns whether this call is the one that set it. **Act on the return.**

    `delivered_narrative_id` is the second write-once column in this module and it
    means something narrower than "the newest narrative": it is the one the reader
    received. A regeneration appends a new version and must leave this pointer
    alone, or the A/B view loses its control -- "the report you actually read"
    would change every time somebody re-ran the job, and no row would record that
    it had.

    So the guard is `IS NULL` rather than an overwrite, in the `attach_narrative`
    shape, and it is `AND status = 'facts_ready'` as well: publishing a `pending`
    report would attach prose to figures that were still moving, and publishing a
    `failed` one would attach prose to a document that says it could not be
    computed.

    A `False` return is the ordinary answer on a re-run, not an error. The caller
    logs it; nothing is rolled back, because the narrative row it just wrote is a
    legitimate second version.
    """
    row = await (
        await conn.execute(
            """
            UPDATE report
               SET delivered_narrative_id = %s,
                   published_at = now(),
                   status = 'published'
             WHERE id = %s
               AND delivered_narrative_id IS NULL
               AND status = 'facts_ready'
            RETURNING id
            """,
            (narrative_id, report_id),
        )
    ).fetchone()
    return row is not None


async def narratives_for(conn: AsyncConnection, *, report_id: int) -> list[StoredNarrative]:
    """Every version written for one report, oldest first.

    Oldest first because that is the order they were produced in and the A/B
    comparison reads as a history. The delivered one is named by
    `report.delivered_narrative_id` and is not necessarily the last.
    """
    rows = await (
        await conn.execute(
            """
            SELECT id, report_id, version, facts_version, prompt_version,
                   skillset_version, model, narrative, agent_run_id, created_at
              FROM report_narrative
             WHERE report_id = %s
             ORDER BY version
            """,
            (report_id,),
        )
    ).fetchall()
    return [
        StoredNarrative(
            id=row["id"],
            report_id=row["report_id"],
            version=row["version"],
            facts_version=row["facts_version"],
            prompt_version=row["prompt_version"],
            skillset_version=row["skillset_version"],
            model=row["model"],
            narrative=row["narrative"],
            agent_run_id=row["agent_run_id"],
            created_at=row["created_at"],
        )
        for row in rows
    ]
