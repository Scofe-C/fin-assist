"""The last-price ordering rule, as data.

This table is the specification. It is imported by a unit test that drives
domain.ticks.supersedes and by a contract test that drives the Lua CAS against
a real Redis, and both assert the same expectations -- which is the only thing
that keeps two implementations of one rule from drifting apart. A case added
here is automatically enforced on both sides.
"""

from __future__ import annotations

from app.domain.ticks import DUPLICATE, NO_SEQ, OUT_OF_ORDER, STORED

BASE_MS = 1_770_000_000_000

# (label, stored, candidate, expected_verdict)
# stored is None for "nothing there yet"; otherwise (as_of_ms, seq).
#
# The expectation is one of `TICK_VERDICTS`, not a bool. Two of the three are
# refusals and they are not interchangeable: only DUPLICATE keeps the tick out of
# the minute bar, because only an identical (timestamp, seq) proves the trade did
# not happen twice. Splitting them recovered 20% of the equities feed's ticks and
# quantity, which had been dropped as duplicates without ever being provable.
CASES: tuple[tuple[str, tuple[int, int] | None, tuple[int, int], str], ...] = (
    ("cold start accepts anything", None, (BASE_MS, NO_SEQ), STORED),
    ("newer timestamp wins", (BASE_MS, 5), (BASE_MS + 1, 1), STORED),
    ("older timestamp loses", (BASE_MS, 5), (BASE_MS - 1, 9999), OUT_OF_ORDER),
    ("same timestamp, higher seq wins", (BASE_MS, 5), (BASE_MS, 6), STORED),
    ("same timestamp, lower seq loses", (BASE_MS, 5), (BASE_MS, 4), OUT_OF_ORDER),
    # Redelivery after a reconnect is normal and must be a no-op, not a
    # rewrite: rewriting would refresh the TTL off a tick that is not new,
    # making a dead feed look alive for as long as it keeps repeating itself.
    ("exact duplicate loses", (BASE_MS, 5), (BASE_MS, 5), DUPLICATE),
    # Only reachable when two providers feed one instrument, since a provider
    # either supplies sequence numbers or does not. Left conservative on
    # purpose: keep the record that carries more information.
    (
        "no-seq cannot displace a seq at the same instant",
        (BASE_MS, 5),
        (BASE_MS, NO_SEQ),
        # Refused, and deliberately not called a duplicate: NO_SEQ proves nothing,
        # so the trade is not claimed never to have happened and the bar takes it.
        OUT_OF_ORDER,
    ),
    ("a seq displaces no-seq at the same instant", (BASE_MS, NO_SEQ), (BASE_MS, 0), STORED),
    # This case said False until a second provider was wired up, and that was
    # wrong in the way this codebase cares about most: NO_SEQ marks an absent
    # sequence, and comparing it as a value made "order unknown" mean "same
    # tick". Finnhub sends no sequence numbers and 80% of its trades share a
    # millisecond with another, so 85% of real trades were rejected -- and
    # rejected ticks never reach the bar accumulator, so minute_bar volume and
    # tick_count were short by the same proportion.
    #
    # An unknown sequence cannot prove duplication, so it must not discard.
    (
        "two trades in one millisecond, neither sequenced, are distinct",
        (BASE_MS, NO_SEQ),
        (BASE_MS, NO_SEQ),
        STORED,
    ),
    # Epoch milliseconds are compared as numbers in Python and as Lua doubles.
    # Both are exact below 2^53; this case is here so a future move to
    # microseconds (which is still fine, ~2.8e15 < 9e15) has to think about it.
    ("large timestamps stay exact", (BASE_MS, 1), (BASE_MS + 1, 1), STORED),
)
