"""How old a quote may be before the alert side refuses to use it.

Block 03 gives two threshold tables, alert-side and display-side, and is
explicit that they must not be mixed. Only the alert-side one is here: it is
what the last-price TTL is derived from in Unit 3 and what the evaluator will
read in Unit 5. The display-side three-tier degradation belongs to the
frontend and is not transcribed until something renders it.

Why the two differ at all: a quote 5 minutes old is fine to *show* (greyed
out, labelled) and unacceptable to *alert* on. Showing a stale number to a
human who can see the label costs nothing; firing an email off one is a false
alarm. Same data, opposite tolerance.
"""

from __future__ import annotations

# Seconds. Beyond this the alert side treats the quote as absent -- meaning
# INSUFFICIENT_DATA, never a fallback value.
ALERT_MAX_AGE_SECONDS: dict[str, int] = {
    "XNYS": 60,
    "XNAS": 60,
    "CRYPTO": 30,
    "XSHG": 180,
    "XSHE": 180,
    "XHKG": 180,
}

# An exchange we have no entry for gets the *strictest* threshold, not the
# most lenient. An unknown exchange is a gap in our own configuration, and the
# safe direction to fail is towards INSUFFICIENT_DATA -- a missed alert is a
# smaller failure than one fired off a price nobody can vouch for.
DEFAULT_ALERT_MAX_AGE_SECONDS = min(ALERT_MAX_AGE_SECONDS.values())


def alert_max_age_seconds(exchange: str) -> int:
    return ALERT_MAX_AGE_SECONDS.get(exchange, DEFAULT_ALERT_MAX_AGE_SECONDS)


# Calendar days. A reference price older than this is treated as absent, so a
# drawdown measured against it becomes INSUFFICIENT_DATA rather than a number.
#
# This is a stand-in for market_clock, and it is deliberately crude. The right
# question is "is there a trading day between that bar and today", and nothing
# in the codebase can answer it yet -- so the wrong-but-safe question is "how
# many calendar days can an exchange legitimately be shut". The binding case is
# not a US holiday weekend (about four days) but the A-share Spring Festival
# and Golden Week closures, which run to roughly nine calendar days once the
# adjacent weekends are counted [Assumption: from the published 2024 and 2025
# closure calendars, not re-derived here]. Fourteen leaves margin over that and
# still catches the failure this exists for: fetch_prev_close having been dead
# for a month while alerts kept firing against a reference nobody refreshed.
#
# Tighten it to a real trading-day count when market_clock lands.
REFERENCE_MAX_AGE_DAYS = 14
