"""016_seed_alert_rule -- a T1 position, a reference price, and one alert rule.

Design doc: Block 02 section 5, Block 01 section 7.

Unit 5 needs something to evaluate. Nothing seeds a watchlist row or a rule, so
without this the alert path runs correctly over an empty set and the walking
skeleton has nothing to prove.

Instrument 2 (BTCUSDT) rather than 1 (AAPL) for one reason: it is the instrument
with a feed that works at any hour. The Finnhub equity feed only carries trades
while a US session is open, so a rule on instrument 1 can only be exercised
between 21:30 and 04:00 local time, and a walking skeleton you can only run at
night is a walking skeleton nobody runs.

## The daily_bar row is synthetic, and that is the point

`drawdown_from_ref(prev_close)` reads the most recent `daily_bar` row before
today, and nothing writes one: that is `fetch_prev_close` (Block 01 section 7),
which belongs to `ingest_poll` and does not exist. Block 01 flags it as the step
most likely to be missed, precisely because a websocket pushes trades and never
a previous close.

Seeding one row keeps the evaluator's query byte-identical to the one the real
poller will feed later. The alternative -- deriving a reference from
`minute_bar` -- needs no migration but builds a read path that gets deleted the
day the poller lands, which would mean the skeleton proved plumbing that never
ships.

Two consequences to know about:

  * `bar_date` is `current_date - 1` at migration time, so the row ages. Once
    more than `staleness.REFERENCE_MAX_MISSED_SESSIONS` sessions have traded
    since it, the evaluator reports INSUFFICIENT_DATA rather than measuring
    against a stale reference. That is the correct behaviour, and re-running this
    seed is how you reset it (see README). The instrument is CRYPTO, which trades
    every day, so here that is simply four days.
  * `close` is a plausible BTC price, not today's. Against a live Binance feed
    a fixed reference either fires immediately or never; the replay fixture is
    built around this number. For a live-feed run, update the row by hand.

## The rule

`sustain_seconds = 60` so that the acceptance run reads as three minute
evaluations: met, elapsed and firing, recovered. `hysteresis_pct` is non-zero
because the JSON Schema and the engine both refuse a rule without it.

Revision ID: 016_seed_alert_rule
Revises: 015_minute_bar_provenance
"""

from __future__ import annotations

import json

from alembic import op

revision = "016_seed_alert_rule"
down_revision = "015_minute_bar_provenance"
branch_labels = None
depends_on = None

USER_ID = 1
INSTRUMENT_ID = 2

# A plausible BTC/USDT close, and the number fixtures/ticks/alert_drawdown.jsonl
# is built around. Not a real observation.
REFERENCE_CLOSE = "61250.10"
SEED_SRC = "seed"

RULE_KEY = "btc-drawdown-dev"
RULE_SPEC: dict[str, object] = {
    "type": "drawdown_from_ref",
    "ref": "prev_close",
    "threshold_pct": 0.05,
    "sustain_seconds": 60,
    "hysteresis_pct": 0.01,
    "notify": {
        "channel": "email",
        "cooldown_minutes": 60,
        "max_per_trading_day": 1,
    },
}


def upgrade() -> None:
    op.execute(
        f"""
        INSERT INTO watchlist (user_id, instrument_id, tier)
        VALUES ({USER_ID}, {INSTRUMENT_ID}, 'position')
        ON CONFLICT (user_id, instrument_id) DO NOTHING
        """  # noqa: S608  module-level integer constants, no user input
    )

    # OHLC all equal: a reference price is a single number, and inventing a
    # spread would put four fabricated values in the database where one is
    # needed. volume is left NULL, which is what "we did not observe it" looks
    # like -- a zero there would be a claim that nothing traded.
    op.execute(
        f"""
        INSERT INTO daily_bar (instrument_id, bar_date, adjust_kind,
                               open, high, low, close, src, as_of)
        VALUES ({INSTRUMENT_ID}, current_date - 1, 'raw',
                {REFERENCE_CLOSE}, {REFERENCE_CLOSE}, {REFERENCE_CLOSE},
                {REFERENCE_CLOSE}, '{SEED_SRC}', now())
        ON CONFLICT (instrument_id, bar_date, adjust_kind) DO NOTHING
        """  # noqa: S608  module-level constants, no user input
    )

    spec = json.dumps(RULE_SPEC).replace("'", "''")
    op.execute(
        f"""
        INSERT INTO alert_rule (user_id, rule_key, version, is_current, spec)
        VALUES ({USER_ID}, '{RULE_KEY}', 1, true, '{spec}'::jsonb)
        ON CONFLICT (user_id, rule_key, version) DO NOTHING
        """  # noqa: S608  module-level constants, no user input
    )


def downgrade() -> None:
    # Three tables point at this rule, and the order below is the FK order:
    # outbox -> alert_event -> alert_rule, with alert_state alongside. Deleting
    # audit rows at all is only defensible because this is a development seed;
    # alert_event is append-only by contract everywhere else.
    op.execute(
        f"""
        DELETE FROM outbox WHERE alert_event_id IN (
          SELECT e.id FROM alert_event e JOIN alert_rule r ON r.id = e.alert_rule_id
          WHERE r.user_id = {USER_ID} AND r.rule_key = '{RULE_KEY}'
        )
        """  # noqa: S608
    )
    op.execute(
        f"DELETE FROM alert_state WHERE alert_rule_id IN "
        f"(SELECT id FROM alert_rule WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}')"  # noqa: S608
    )
    op.execute(
        f"DELETE FROM alert_event WHERE alert_rule_id IN "
        f"(SELECT id FROM alert_rule WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}')"  # noqa: S608
    )
    op.execute(
        f"DELETE FROM alert_rule WHERE user_id = {USER_ID} AND rule_key = '{RULE_KEY}'"  # noqa: S608
    )
    op.execute(
        f"DELETE FROM daily_bar WHERE instrument_id = {INSTRUMENT_ID} AND src = '{SEED_SRC}'"  # noqa: S608
    )
    op.execute(
        f"DELETE FROM watchlist WHERE user_id = {USER_ID} AND instrument_id = {INSTRUMENT_ID}"  # noqa: S608
    )
