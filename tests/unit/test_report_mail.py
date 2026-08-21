"""The report mail: what it says, what it says when there is nothing to add, and
what makes it exactly one.

Block 07 section 2.6. Nothing here needs a database. The payload is pure, the
dedup key is a hash of a natural key, and `build_message` is a renderer -- which
is the whole reason all three live where they can be tested without one.

The claim this file exists to hold is section 2.6's hardest sentence: **a report
whose narrative never arrived still produces a mail, and that mail says so.**
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services.outbox import build_message
from app.services.report import (
    NARRATIVE_FALLBACK,
    mail_payload,
    render_facts,
    report_dedup_key,
    report_url,
)
from app.settings import Settings, report_base_url
from tests.unit.test_report_render import facts

BASE = "http://localhost:3000"


def payload(**overrides: object) -> dict:
    document = dict(
        to="reader@example.test",
        report_id=1366,
        period_kind="monthly",
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        facts=facts(),
        base_url=BASE,
    )
    document.update(overrides)
    return mail_payload(**document)  # type: ignore[arg-type]


# -- the body -------------------------------------------------------------------


def test_the_mail_carries_the_figures_table_unchanged():
    """One producer, three consumers, and this is the third.

    Not "a table like the one the model saw" -- the same string. Section 2.6 asks
    for the numbers to reach the mail with their `as_of` and their coverage, and
    the way that requirement is met is by not writing a second renderer: the
    coverage ratio, the FX date and every refusal in words are already in there.
    """
    body = payload()["rendered"]
    assert render_facts(facts()) in body


def test_the_link_is_above_the_table_where_a_reader_meets_it_first():
    """The narrative is appended at the end, so the link cannot go there.

    A URL after sixty lines of figures is a URL below the fold in every mail
    client, and on the fallback path it would sit after a sentence telling the
    reader to go and look at the page.
    """
    rendered = payload()["rendered"]
    head = rendered.split("\n\n", 1)[0]
    assert f"{BASE}/reports/1366" in head
    assert "not advice" in head


def test_a_trailing_slash_on_the_configured_url_does_not_double():
    """`PUBLIC_BASE_URL=http://host:3000/` is a thing somebody writes."""
    assert report_url("http://host:3000/", 7) == "http://host:3000/reports/7"
    assert report_url("http://host:3000", 7) == "http://host:3000/reports/7"


def test_the_subject_names_the_period_rather_than_the_report():
    """A surrogate id in a subject line is unreadable and unsortable in an inbox.

    `/reports/{id}` is how the archive addresses one -- Unit 29c's decision -- and
    it is deliberately not how a person is told which month arrived.
    """
    subject = payload()["subject"]
    assert subject == "[fin-assist] Monthly report: 2026-07-01 to 2026-07-31"


# -- the fallback ---------------------------------------------------------------


def test_a_fresh_payload_is_pending_and_carries_the_sentence_it_may_need():
    """Written by the enqueuer, before anybody knows whether it will be needed.

    That ordering is the point. Whoever discovers the narrative failed may be a
    job that never ran, so the sentence cannot be written at discovery time.
    """
    document = payload()
    assert document["narrative_status"] == "pending"
    assert document["narrative_fallback"] == NARRATIVE_FALLBACK


@pytest.mark.parametrize("status", ["pending", "failed", "skipped"])
def test_a_mail_with_no_narrative_still_goes_and_says_so(status: str, monkeypatch):
    """Section 2.6, and `pending` is the case most likely to reach production.

    `failed` and `skipped` mean a job ran and decided something. `pending` means
    nobody ever looked -- the narrative job went `dead`, or was never dequeued, or
    the worker was down when the five-minute window closed. A fallback that only
    fired on a status somebody remembered to set would be absent in exactly the
    case where nobody was there to set one.
    """
    monkeypatch.setenv("SMTP_FROM", "fin-assist@localhost")
    document = payload()
    document["narrative_status"] = status
    body = build_message(document).get_content()
    assert NARRATIVE_FALLBACK in body
    assert render_facts(facts()) in body


def test_a_ready_narrative_replaces_the_sentence_rather_than_joining_it():
    """Both would be a mail carrying an analysis and an apology for its absence."""
    document = payload()
    document["narrative_status"] = "ready"
    document["narrative"] = "July closed higher than it opened."
    body = build_message(document).get_content()
    assert "July closed higher than it opened." in body
    assert NARRATIVE_FALLBACK not in body


def test_an_alert_mail_is_unchanged_by_the_fallback_branch():
    """Alerts set no `narrative_fallback`, and their bytes must not move.

    An alert template already states the symbol, the price, the drawdown and the
    threshold, so a missing paragraph is silent by design -- and a sentence
    apologising for it would be noise on the one channel this project is most
    careful about. The branch is `elif payload.get(...)`, so the key's absence is
    what keeps them apart.
    """
    alert = {
        "to": "reader@example.test",
        "subject": "[fin-assist] BTCUSDT is 5.02% below its reference",
        "rendered": "BTCUSDT (BINANCE) FIRING",
        "narrative_status": "failed",
    }
    assert build_message(alert).get_content().strip() == "BTCUSDT (BINANCE) FIRING"


# -- exactly one ----------------------------------------------------------------


def test_the_key_is_the_periods_identity_and_not_the_rows():
    """A report is about a period, and a reader must not receive July twice.

    Hashing `report.id` would tie the mail to a surrogate. The natural key is what
    `UNIQUE (user_id, period_kind, period_start)` already calls one report, so if a
    row were ever rewritten under a new id the second mail collides and is dropped
    -- which is the outcome, not a bug to be worked around.
    """
    key = report_dedup_key(user_id=1, period_kind="monthly", period_start=date(2026, 7, 1))
    assert key == report_dedup_key(
        user_id=1, period_kind="monthly", period_start=date(2026, 7, 1)
    )
    assert key != report_dedup_key(
        user_id=2, period_kind="monthly", period_start=date(2026, 7, 1)
    )
    assert key != report_dedup_key(
        user_id=1, period_kind="weekly", period_start=date(2026, 7, 1)
    )
    assert key != report_dedup_key(
        user_id=1, period_kind="monthly", period_start=date(2026, 8, 1)
    )


def test_the_key_reads_like_the_alert_key_because_it_is_built_the_same_way():
    """sha256 of a `|`-joined material string, so a person comparing the two is
    not left asking whether the difference means something."""
    key = report_dedup_key(user_id=1, period_kind="monthly", period_start=date(2026, 7, 1))
    assert len(key) == 64
    assert set(key) <= set("0123456789abcdef")


# -- the link points somewhere ----------------------------------------------------
#
# The one part of this feature that fails **silently**. A wrong base URL still
# produces a mail that is written, queued, delivered and read; only clicking it
# says anything, and nothing in this suite or in `tests/contract/` clicks.


def settings(**overrides: object) -> Settings:
    """A Settings with the developer's own `.env` deliberately out of the way.

    `_env_file=None` because `model_config` names `.env`, and this box has
    `WEB_UI_PORT=3100` in it -- so without this the "unset" case reads 3100 and the
    test asserts the machine it happens to run on rather than the default.
    """
    base = dict(database_url="postgresql://x", redis_url="redis://y")
    base.update(overrides)
    return Settings(_env_file=None, **base)  # type: ignore[arg-type]


def test_the_default_link_follows_the_port_the_ui_is_published_on():
    """One variable says which port, not two that can disagree.

    This shipped for one commit as a literal `http://localhost:3000` default, on a
    box whose `.env` says `WEB_UI_PORT=3100` -- so every report mail written that
    day carried a link to a port nothing listens on, and the live verification that
    read those mails out of MailHog could not have noticed.
    """
    assert report_base_url(settings(web_ui_port=3100)) == "http://localhost:3100"
    assert report_base_url(settings()) == "http://localhost:3000"


def test_an_explicit_url_wins_and_needs_no_port_at_all():
    """Deriving is the default, not the rule. Behind a proxy or a real hostname
    there is no port to derive from, which is the case the override exists for --
    the `llm_provider` convention, where empty means "decide for me"."""
    resolved = report_base_url(
        settings(web_ui_port=3100, public_base_url="https://fin.example.com")
    )
    assert resolved == "https://fin.example.com"
    assert report_url(resolved, 42) == "https://fin.example.com/reports/42"
