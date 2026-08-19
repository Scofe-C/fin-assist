"""Materialise exchange calendars into app/domain/calendar_data.py.

    uv run --group calendars python scripts/capture_exchange_calendar.py
    uv run --group calendars python scripts/capture_exchange_calendar.py --write

THIS IS NOT A GATE. It needs `exchange-calendars`, which lives in the `calendars`
dependency group and is installed by neither CI nor the image, so it can never
run inside check_all.py. It is a developer tool in the same family as
capture_ws_fixture.py and capture_bar_fixture.py: run it, read the diff, commit
the result.

## Why a capture rather than the library at runtime

`exchange-calendars` drags in pandas and numpy for a measured +198MB, against a
backend image that is about 316MB. Block 01 settled that once by accepting the
cost and raising the budget; Unit 26a overturns it, because the library is
answering a question whose answer is a few thousand dates and does not change
between two runs of one version. Running it once and committing the answers
costs nothing at runtime.

What the original decision was really protecting against was rot: a hand-written
calendar goes quietly wrong, because A-share holidays are announced yearly by
the State Council with no derivable rule. `VALID_THROUGH` is the answer to that,
and it is the reason this file is worth the trouble -- it is read from each
calendar's own `last_session` rather than chosen, so past the horizon
`market_clock` refuses loudly instead of extrapolating. Measured at the first
capture: the US calendars reach 2027-08-19 while XSHG stops at 2026-12-31, a
year and a half apart. One chosen horizon would have invented A-share trading
days that the library itself declines to claim.

## Two properties this script owes its output

**Determinism.** Exchanges sorted, dates sorted, pattern ids assigned in order of
first appearance along that sorted walk. Extending the horizon by a year has to
be an append-only diff; ids that shuffled with dict iteration order would let a
library bump rewrite the whole file and hide the real change inside the noise.

**Bounds that are checked rather than assumed.** Every session must open and
close on the same UTC date as its own label. The generated file expresses a
session as minutes within one UTC day, so a session straddling midnight UTC
would be silently truncated. No exchange captured here does; one that did would
abort the capture by name instead of emitting a quietly wrong row.

`float` appears nowhere on purpose, annotations included:
scripts/check_no_float_money.py allowlists exactly one file and this is not it.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TARGET = REPO_ROOT / "app" / "domain" / "calendar_data.py"

# The exchanges app/domain/staleness.py keys its two threshold tables by, minus
# the pseudo-exchange CRYPTO, which has no calendar and must not be given one: a
# 24/7 venue cannot be expressed as minutes inside one UTC day, since its end is
# 24:00 and that is the next date. `market_clock.is_continuous` answers for it
# ahead of any table lookup.
#
# XSHE is deliberately absent. `exchange_calendars` has no XSHE calendar at all
# -- get_calendar raises InvalidCalendarName -- so Shenzhen is the first real
# `no_calendar_for_exchange`. Pointing it at XSHG to fill the hole would be an
# assumption wearing a measurement's clothes.
EXCHANGES = ("ARCX", "XHKG", "XNAS", "XNYS", "XSHG")

DEFAULT_YEARS_BACK = 3
MINUTES_PER_DAY = 1440


class CaptureError(Exception):
    """The library answered something this file shape cannot represent."""


def _minute_of_day(stamp: datetime, exchange: str, session: date, field: str) -> int:
    """Minutes from UTC midnight, refusing anything this encoding would lose."""
    moment = stamp.astimezone(UTC)
    if moment.second or moment.microsecond:
        raise CaptureError(f"{exchange} {session} {field}: sub-minute precision at {moment}")
    if moment.date() != session:
        raise CaptureError(
            f"{exchange} {session} {field}: falls on {moment.date()}, not its own session "
            "date. This encoding is minutes within one UTC day and cannot hold it."
        )
    return moment.hour * 60 + moment.minute


def _pattern_for(row: object, exchange: str, session: date) -> str:
    """One session as 'HH:MM-HH:MM' in UTC, a lunch break as two ranges.

    A string rather than a tuple of ints because the generated file is read by
    people: '01:30-03:30,05:00-07:00' is a reviewable diff and ((90, 210), (300,
    420)) is not. market_clock parses it once.
    """
    opened = row["open"]  # type: ignore[index]
    closed = row["close"]  # type: ignore[index]
    break_start = row["break_start"]  # type: ignore[index]
    break_end = row["break_end"]  # type: ignore[index]

    day_open = _minute_of_day(opened, exchange, session, "open")
    day_close = _minute_of_day(closed, exchange, session, "close")
    bounds = [(day_open, day_close)]

    # NaT is the pandas absent value and, like NaN, is not equal to itself. Read
    # that way rather than by importing pandas for one comparison. A break the
    # library reports and this script dropped would turn a lunch hour into
    # tradeable time, which is the defect this whole module exists to avoid.
    has_break = break_start == break_start and break_end == break_end
    if has_break:
        gap_start = _minute_of_day(break_start, exchange, session, "break_start")
        gap_end = _minute_of_day(break_end, exchange, session, "break_end")
        bounds = [(day_open, gap_start), (gap_end, day_close)]

    for start, end in bounds:
        if not 0 <= start < end <= MINUTES_PER_DAY:
            raise CaptureError(f"{exchange} {session}: bounds {start}-{end} are not sane")

    return ",".join(f"{s // 60:02d}:{s % 60:02d}-{e // 60:02d}:{e % 60:02d}" for s, e in bounds)


def capture(exchange: str, valid_from: date) -> tuple[date, tuple[str, ...], dict[date, int]]:
    """One exchange: its horizon, its distinct session patterns, and its sessions."""
    import exchange_calendars as ec

    calendar = ec.get_calendar(exchange)
    valid_through = calendar.last_session.date()

    schedule = calendar.schedule
    patterns: list[str] = []
    index_of: dict[str, int] = {}
    sessions: dict[date, int] = {}

    for label in sorted(schedule.index):
        session = label.date()
        if session < valid_from or session > valid_through:
            continue
        pattern = _pattern_for(schedule.loc[label], exchange, session)
        if pattern not in index_of:
            index_of[pattern] = len(patterns)
            patterns.append(pattern)
        sessions[session] = index_of[pattern]

    if not sessions:
        raise CaptureError(f"{exchange}: no sessions between {valid_from} and {valid_through}")

    return valid_through, tuple(patterns), sessions


Captured = dict[str, tuple[date, tuple[str, ...], dict[date, int]]]


def _aliases(captured: Captured) -> dict[str, str]:
    """Exchanges whose captured calendar is identical to an earlier one.

    Three US calendars are one calendar in practice, and saying so cuts the
    generated file by roughly two thirds. Whether they really are identical is
    checked here rather than assumed: ARCX and XNYS are separate venues and an
    early close either of them did not share would drop it out of this map and
    give it its own sessions.
    """
    names = sorted(captured)
    alias_of: dict[str, str] = {}
    for name in names:
        for other in names:
            if other >= name or other in alias_of:
                continue
            if captured[name][1:] == captured[other][1:]:
                alias_of[name] = other
                break
    return alias_of


def _render(captured: Captured, valid_from: date, captured_at: date, library: str) -> str:
    """The generated module as text. Sorted throughout; see the determinism note."""
    names = sorted(captured)
    alias_of = _aliases(captured)
    out: list[str] = []

    def line(text: str = "") -> None:
        out.append(text)

    def as_date(value: date) -> str:
        return f"date({value.year}, {value.month}, {value.day})"

    line('"""Captured exchange calendars. GENERATED -- do not hand-edit.')
    line()
    line("Regenerate with:")
    line()
    line("    uv run --group calendars python scripts/capture_exchange_calendar.py --write")
    line()
    line(f"Captured from {library}. A session is UTC minutes within one UTC day, written")
    line("'HH:MM-HH:MM', and a lunch break is two comma-separated ranges.")
    line()
    line("A date absent from SESSIONS but inside the horizon is a day the exchange was")
    line("shut. A date outside the horizon is a question this capture cannot answer, and")
    line("market_clock refuses it rather than extrapolating -- which is the whole point of")
    line("VALID_THROUGH being each calendar's own last_session rather than a chosen date.")
    line('"""')
    line()
    line("from __future__ import annotations")
    line()
    line("from datetime import date")
    line()
    line(f"CAPTURED_AT = {as_date(captured_at)}")
    line(f'LIBRARY = "{library}"')
    line()
    line("# CRYPTO is not here and must not be: a 24/7 venue has no session bounds inside a")
    line("# UTC day. market_clock.is_continuous answers for it ahead of this table.")
    line("# XSHE is not here either -- exchange_calendars has no such calendar, so Shenzhen")
    line("# is a real gap rather than a silent alias of Shanghai.")
    line("VALID_FROM: dict[str, date] = {")
    for name in names:
        line(f'    "{name}": {as_date(valid_from)},')
    line("}")
    line()
    line("VALID_THROUGH: dict[str, date] = {")
    for name in names:
        line(f'    "{name}": {as_date(captured[name][0])},')
    line("}")
    line()
    line("# Exchanges whose captured calendar was identical to another's, checked and not")
    line("# assumed. An exchange that diverges on one early close drops out of here and")
    line("# carries its own sessions below.")
    line("ALIAS_OF: dict[str, str] = {")
    for name in sorted(alias_of):
        line(f'    "{name}": "{alias_of[name]}",')
    line("}")
    line()
    line("PATTERNS: dict[str, tuple[str, ...]] = {")
    for name in names:
        if name in alias_of:
            continue
        line(f'    "{name}": (')
        for pattern in captured[name][1]:
            line(f'        "{pattern}",')
        line("    ),")
    line("}")
    line()
    line("SESSIONS: dict[str, dict[date, int]] = {")
    for name in names:
        if name in alias_of:
            continue
        sessions = captured[name][2]
        line(f'    "{name}": {{')
        for session in sorted(sessions):
            line(f"        {as_date(session)}: {sessions[session]},")
        line("    },")
    line("}")
    line()
    return "\n".join(out)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Capture exchange calendars.")
    parser.add_argument(
        "--write",
        action="store_true",
        help="write app/domain/calendar_data.py; without it the module goes to stdout",
    )
    parser.add_argument(
        "--years-back",
        type=int,
        default=DEFAULT_YEARS_BACK,
        help="how far back to capture (default 3, matching the Alpaca history depth)",
    )
    args = parser.parse_args(argv)

    try:
        import exchange_calendars as ec
    except ImportError:
        print(
            "exchange_calendars is not installed. It lives in the `calendars` group, which "
            "neither CI nor the image installs. Run:\n"
            "    uv run --group calendars python scripts/capture_exchange_calendar.py --write",
            file=sys.stderr,
        )
        return 2

    captured_at = datetime.now(UTC).date()
    valid_from = captured_at - timedelta(days=365 * args.years_back)

    captured: Captured = {}
    for exchange in EXCHANGES:
        try:
            captured[exchange] = capture(exchange, valid_from)
        except CaptureError as exc:
            print(f"FAIL {exchange}: {exc}", file=sys.stderr)
            return 1
        through, patterns, sessions = captured[exchange]
        print(
            f"{exchange}: {len(sessions)} sessions, {len(patterns)} patterns, through {through}",
            file=sys.stderr,
        )

    alias_of = _aliases(captured)
    for name in sorted(alias_of):
        print(f"{name}: identical to {alias_of[name]}, aliased", file=sys.stderr)

    rendered = _render(captured, valid_from, captured_at, f"exchange_calendars=={ec.__version__}")

    if args.write:
        TARGET.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"wrote {TARGET.relative_to(REPO_ROOT)}", file=sys.stderr)
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
