"""`ReportListOut`, `ReportOut` and the CSV must declare exactly what they produce.

Same argument as `test_portfolio_wire.py` and `test_holding_wire.py`: FastAPI
validates a response against the declared type and **silently drops** keys the type
does not name, so an undeclared field stops arriving while the endpoint keeps
answering 200.

This is the case that argument was written for. `ReportOut.facts` is a whole
`FactsV1` tree -- thirteen sections, sixty leaves -- so a top-level key check would
guard six keys out of seventy and pass while the document arrived hollow. The walk
goes to the bottom.

The CSV is here rather than in a contract test because it is a pure function of a
stored row, and because the thing worth pinning about it is a shape a browser
cannot show you: that a refusal never lands in the `value` column.
"""

from __future__ import annotations

import csv
import io
from datetime import UTC, date, datetime
from typing import get_type_hints

import pytest

from app.services.report import (
    CSV_HEADER,
    FACT_UNAVAILABLE_KINDS,
    REPORT_UNAVAILABLE_KINDS,
    AttributionRow,
    DataQualityFacts,
    FactsV1,
    NarrativeOut,
    PeriodFacts,
    PnlFacts,
    PositionsFacts,
    PreferencesFacts,
    PrevPeriodFacts,
    ReportListOut,
    ReportOut,
    ReportSummaryOut,
    RiskFacts,
    ValueFacts,
    _summary,
    facts_csv,
)
from app.store.report import StoredReport
from tests.unit.test_report_render import facts

NOW = datetime(2026, 8, 20, 12, 0, tzinfo=UTC)


def stored(**over: object) -> StoredReport:
    fields: dict[str, object] = {
        "id": 7,
        "user_id": 1,
        "period_kind": "monthly",
        "period_start": date(2026, 7, 1),
        "period_end": date(2026, 7, 31),
        "facts": facts(),
        "facts_version": "1.0.0",
        "status": "published",
        "delivered_narrative_id": 3,
        "published_at": NOW,
        "created_at": NOW,
    }
    fields.update(over)
    return StoredReport(**fields)  # type: ignore[arg-type]


def rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text)))


# -- the declared shapes ---------------------------------------------------------


def test_a_summary_declares_every_key_it_produces():
    assert set(_summary(stored())) == set(get_type_hints(ReportSummaryOut))


def test_the_list_and_the_detail_agree_on_what_a_row_is():
    """One producer for the archive row, on both endpoints.

    `/reports` and `/reports/{id}` return the same `ReportSummaryOut` from the same
    `_summary`, which is Unit 17's rule about `HoldingOut.position` being the list's
    own row: two computations of one figure can disagree, and a single-subject
    fixture is exactly the thing that cannot see it.
    """
    declared = get_type_hints(ReportListOut)
    assert set(declared) == {"as_of", "base_currency", "reports"}
    assert declared["reports"] == list[ReportSummaryOut]
    assert get_type_hints(ReportOut)["report"] == ReportSummaryOut | None


def test_the_facts_tree_is_declared_all_the_way_down():
    """The walk a top-level key check would have skipped.

    Sixty-odd leaves under one key. If `ReportOut.facts` were `dict[str, object]`
    the endpoint would still answer 200, `openapi.json` would carry no schema, and
    `openapi-typescript` would emit `{[key: string]: unknown}` -- the page would
    receive the whole document as nothing.
    """
    assert get_type_hints(ReportOut)["facts"] == FactsV1 | None

    document = facts()
    top = get_type_hints(FactsV1)
    assert set(document) == set(top)

    nested = {
        "period": PeriodFacts,
        "data_quality": DataQualityFacts,
        "value": ValueFacts,
        "pnl": PnlFacts,
        "risk": RiskFacts,
        "positions": PositionsFacts,
        "prev_period": PrevPeriodFacts,
        "preferences": PreferencesFacts,
    }
    for key, shape in nested.items():
        assert set(document[key]) == set(get_type_hints(shape)), key
    assert set(document["attribution"][0]) == set(get_type_hints(AttributionRow))


def test_a_narrative_says_what_wrote_it():
    """Three of the four version numbers, on the row a reader is looking at.

    `skillset_version` is the fourth and is deliberately absent from the wire: it is
    NULL on every row this build writes, and a key that is always null invites a
    renderer to show an empty field where the honest answer is that skills do not
    exist yet.
    """
    declared = set(get_type_hints(NarrativeOut))
    assert declared == {
        "version",
        "facts_version",
        "prompt_version",
        "model",
        "text",
        "created_at",
    }


# -- refusals --------------------------------------------------------------------


def test_a_report_level_refusal_does_not_borrow_a_facts_token():
    """Unit 23's rule, between two closed sets rather than inside one.

    A `FACT_UNAVAILABLE_KINDS` token means the report is fine and one section of it
    is thin. `unknown_report` means there is nothing to open. They send a reader to
    opposite places, so they are two tuples and the overlap must stay empty.
    """
    assert REPORT_UNAVAILABLE_KINDS == ("unknown_report",)
    assert not set(REPORT_UNAVAILABLE_KINDS) & set(FACT_UNAVAILABLE_KINDS)


def test_a_document_from_another_major_refuses_all_three_headline_figures():
    """One claim about the document, not three coincidences about its keys.

    Section 2.2's A/B rule is per major version. A stored row under a different
    major may still happen to have a `value.twr` key, and reading it would be
    comparing two things the schema says are not comparable -- silently, and only
    for the fields that happened to survive.
    """
    row = _summary(stored(facts_version="2.0.0"))

    for field in ("coverage", "twr", "pnl_total"):
        assert row[field] == {
            "available": False,
            "reason": "facts_version_incomparable",
        }, field
    # The row itself still renders: a reader can see the period existed.
    assert row["period_start"] == "2026-07-01"
    assert row["facts_version"] == "2.0.0"


def test_prose_availability_is_not_read_off_the_status():
    """Two claims that happen to move together, kept apart.

    `publish` sets `status` and `delivered_narrative_id` in one statement, so today
    they agree. They are still different questions -- one about where the row is in
    its lifecycle, one about whether there is anything to read -- and a future
    status that also has prose would make the collapsed version wrong.
    """
    assert _summary(stored())["narrative_available"] is True
    assert _summary(stored(delivered_narrative_id=None))["narrative_available"] is False
    assert (
        _summary(stored(status="published", delivered_narrative_id=None))[
            "narrative_available"
        ]
        is False
    )


# -- the export ------------------------------------------------------------------


def test_the_csv_never_puts_a_refusal_in_the_value_column():
    """The column that exists so a spreadsheet stays numeric.

    `not_implemented` in a numeric column becomes text or an error, and either way
    "cannot be computed" has become a number's neighbour -- missing-is-not-zero
    surviving one format further than the page.
    """
    table = rows(facts_csv(stored()))

    assert table[0] == list(CSV_HEADER)
    refusals = [row for row in table[1:] if row[3]]
    assert refusals, "the fixture has withheld sections; some row must carry a reason"
    for row in refusals:
        assert row[2] == "", row
        assert row[3] in FACT_UNAVAILABLE_KINDS, row


def test_a_boolean_is_written_the_way_the_document_spells_it():
    """`str(True)` is Python's spelling and nobody else's.

    The source is `jsonb`, where the value is `true`, and a spreadsheet reading
    `False` gets a string while `false` is a value it understands. Found by opening
    the file rather than by a test, which is why the assertion is on the cell.
    """
    fields = {(row[0], row[1]): row[2] for row in rows(facts_csv(stored()))[1:]}

    assert fields[("period", "partial")] == "false"


def test_the_csv_leads_with_the_frame_and_the_coverage():
    """`page-reports.md`'s one acceptance that survived the archive decision.

    An export is read later and out of context. If its own coverage statement is not
    in it, the gaps behind every figure below become invisible, and a reader treats
    a month missing a fortnight of bars as a complete month.
    """
    table = rows(facts_csv(stored()))
    sections = [row[0] for row in table[1:]]
    fields = {(row[0], row[1]): row[2] for row in table[1:]}

    assert sections.index("data_quality") < sections.index("value")
    assert fields[("period", "sessions_count")] == "22"
    assert fields[("data_quality", "coverage")] == "0.9091"
    assert fields[("report", "facts_version")] == "1.0.0"


def test_the_csv_carries_full_precision_where_the_page_rounds():
    """The one place the two renderings of a report deliberately disagree.

    `render_facts` quantizes, because it is what a reader and `verify_within` share.
    This is an export of the frozen document, and a lossy export in a format whose
    entire purpose is further arithmetic is the wrong trade. Asserted rather than
    left to be discovered by whoever compares a screen to a spreadsheet.
    """
    fields = {(row[0], row[1]): row[2] for row in rows(facts_csv(stored()))[1:]}

    assert fields[("pnl", "total")] == "16227.03338931999999999991"


def test_every_attribution_row_survives_as_three_cells():
    """A report is a tree and this file is four columns, so the flattening is the
    interesting part. One wide row would need a column per leaf -- sixty of them,
    most empty on any given period, and a new one whenever the schema grows."""
    fields = {(row[0], row[1]) for row in rows(facts_csv(stored()))[1:]}

    for symbol in ("MSFT", "SOLUSDT"):
        for field in ("contribution", "weight_avg", "return"):
            assert ("attribution", f"{symbol}.{field}") in fields


@pytest.mark.parametrize("section", ["alerts", "prev_period"])
def test_a_section_that_can_be_absent_whole_still_produces_a_row(section: str):
    """`alerts` and `prev_period` are the two sections that refuse as a unit.

    A section that vanished from the file would be indistinguishable from a report
    that had nothing to say, which is the distinction the whole schema is built to
    keep.
    """
    document = facts()
    document[section] = {"available": False, "reason": "no_prior_period"}

    table = rows(facts_csv(stored(facts=document)))

    matching = [row for row in table[1:] if row[0] == section]
    assert len(matching) == 1
    assert matching[0][2] == ""
    assert matching[0][3] == "no_prior_period"
