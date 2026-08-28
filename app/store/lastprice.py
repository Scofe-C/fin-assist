"""The last-price store: `lp:{instrument_id}` in Redis, guarded by a Lua CAS.

Block 01 section 4 fixes three clauses that this module exists to hold up:

  1. Single writer. Only the streamer calls put(). Everything else reads.
  2. Redis is the *only* last-price source; Postgres does not keep one. Two
     stores holding the same value guarantees a future afternoon spent
     working out which one is telling the truth.
  3. A cold start is INSUFFICIENT_DATA, not 0. Redis runs with --save "", so
     every key is gone after a restart. get() returning None is that state,
     and callers must not turn it into a number.

The Lua script is the price of choosing Redis. Postgres would have expressed
the guard as `WHERE excluded.as_of > existing.as_of` on the upsert; Redis has
no such clause, and doing read-then-write in the client opens a window where
two ticks interleave and the older one wins. The comparison has to execute
inside the server, and inside the server means Lua.

Why the stored timestamp is an integer and not RFC3339 text: see the docstring
of domain.ticks.to_epoch_ms. Short version -- Lua cannot parse dates, so text
would be compared lexicographically, and lexicographic order over timestamps
is not chronological order once two providers format them differently.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from redis.asyncio import Redis

from app.domain.money import parse, serialize
from app.domain.ticks import DUPLICATE, NO_SEQ, OUT_OF_ORDER, STORED, Point, Tick, from_epoch_ms

KEY_PREFIX = "lp:"

# KEYS[1] = lp:{instrument_id}
# ARGV    = price, as_of_ms, src, seq, ttl_seconds
# Returns 1 if the tick was stored, 0 if an equal-or-newer one was already there.
#
# This must stay behaviourally identical to domain.ticks.supersedes. The
# contract test drives both over one shared case table; if you edit either
# side, that test is the thing that notices.
#
# NO_SEQ is interpolated from the domain constant rather than written as a
# literal -1 here. The sentinel was already defined once, in the rule's own
# module, and this is the second implementation of that rule -- a hardcoded
# copy is exactly how the two drift.
CAS_UPSERT_LUA = f"""
local stored_ms = redis.call('HGET', KEYS[1], 'as_of_ms')
local cand_ms   = tonumber(ARGV[2])
local cand_seq  = tonumber(ARGV[4])
local no_seq    = {NO_SEQ}

-- Return codes, mirroring domain.ticks.TICK_VERDICTS. Two refusals rather than
-- one, because only a provable duplicate must be kept out of the minute bar; a
-- distinct trade that arrived late still happened. Numbered so 1 stays "stored"
-- and an old caller reading truthiness would break loudly on 2 rather than
-- quietly treating a refusal as a write -- which is why `put` returns the token
-- and never a bool.
local R_DUPLICATE   = 0
local R_STORED      = 1
local R_OUT_OF_ORDER = 2

if stored_ms then
  local s_ms  = tonumber(stored_ms)
  local s_seq = tonumber(redis.call('HGET', KEYS[1], 'seq')) or no_seq
  if cand_ms < s_ms then return R_OUT_OF_ORDER end
  -- Both sequences absent means the provider gave no ordering information for
  -- either tick, so they cannot be shown to be the same tick and must not be
  -- discarded. See domain.ticks.verdict for what this cost when NO_SEQ was
  -- compared as an ordinary value.
  local both_unknown = cand_seq == no_seq and s_seq == no_seq
  if cand_ms == s_ms and not both_unknown and cand_seq <= s_seq then
    -- Identical (timestamp, seq) with a real sequence on both sides is the only
    -- shape that proves the same tick twice. A lower real seq at the same
    -- instant, or NO_SEQ meeting a real seq, is refused without that claim.
    if cand_seq == s_seq and cand_seq ~= no_seq then
      return R_DUPLICATE
    end
    return R_OUT_OF_ORDER
  end
end

redis.call('HSET', KEYS[1],
           'price', ARGV[1], 'as_of_ms', ARGV[2], 'src', ARGV[3], 'seq', ARGV[4])
redis.call('EXPIRE', KEYS[1], ARGV[5])
return 1
"""

# The Lua returns a number; the rule is stated in tokens. Mapped here rather than
# in the caller so the two implementations meet in one place.
_VERDICT_BY_CODE = {0: DUPLICATE, 1: STORED, 2: OUT_OF_ORDER}

_script: Any = None


def key(instrument_id: int) -> str:
    return f"{KEY_PREFIX}{instrument_id}"


def _cas(client: Redis) -> Any:
    """Register the script once per process.

    register_script sends EVALSHA and falls back to EVAL on NOSCRIPT, so a
    Redis restart (which empties the script cache) reloads it transparently
    instead of erroring out.
    """
    global _script
    if _script is None:
        _script = client.register_script(CAS_UPSERT_LUA)
    return _script


def reset_script_cache() -> None:
    """Drop the registered script. Tests that swap clients need this."""
    global _script
    _script = None


@dataclass(frozen=True, slots=True)
class LastPrice:
    instrument_id: int
    price: Decimal
    as_of: datetime
    src: str
    seq: int

    @property
    def point(self) -> Point:
        from app.domain.ticks import to_epoch_ms

        return Point(as_of_ms=to_epoch_ms(self.as_of), seq=self.seq)


async def put(client: Redis, tick: Tick, ttl_seconds: int) -> str:
    """Store the tick if it supersedes what is there. One of `TICK_VERDICTS`.

    A token rather than a bool, because the caller has two questions and they
    have different answers: whether to move the last price, and whether the bar
    accumulator should see the tick. Only `DUPLICATE` answers no to both.

    The TTL is what stops a dead feed from leaving a price behind that looks
    current forever. It is set on every accepted write, so it tracks the last
    *accepted* tick rather than the last connection attempt: when the ticks
    stop, the key ages out and readers get absent, which is the honest answer.
    """
    result = await _cas(client)(
        keys=[key(tick.instrument_id)],
        args=[
            serialize(tick.price),
            str(tick.as_of_ms),
            tick.src,
            str(tick.seq),
            str(ttl_seconds),
        ],
    )
    return _VERDICT_BY_CODE[int(result)]


async def get(client: Redis, instrument_id: int) -> LastPrice | None:
    """Read the stored last price, or None if there is none.

    None means absent -- no tick since the last Redis restart, or the key aged
    out. It is not a price of zero and callers must not coerce it into one:
    the alert side turns it into INSUFFICIENT_DATA, the UI renders it as "no
    data". Anything that renders 0 here is a bug (Block 01 section 4 clause 3).
    """
    stored = await client.hgetall(key(instrument_id))
    if not stored:
        return None
    return LastPrice(
        instrument_id=instrument_id,
        price=parse(stored["price"]),
        as_of=from_epoch_ms(int(stored["as_of_ms"])),
        src=stored["src"],
        seq=int(stored.get("seq", NO_SEQ)),
    )
