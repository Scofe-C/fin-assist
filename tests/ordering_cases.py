"""The last-price ordering rule, as data.

This table is the specification. It is imported by a unit test that drives
domain.ticks.supersedes and by a contract test that drives the Lua CAS against
a real Redis, and both assert the same expectations -- which is the only thing
that keeps two implementations of one rule from drifting apart. A case added
here is automatically enforced on both sides.
"""

from __future__ import annotations

from app.domain.ticks import NO_SEQ

BASE_MS = 1_770_000_000_000

# (label, stored, candidate, expected_accept)
# stored is None for "nothing there yet"; otherwise (as_of_ms, seq).
CASES: tuple[tuple[str, tuple[int, int] | None, tuple[int, int], bool], ...] = (
    ("cold start accepts anything", None, (BASE_MS, NO_SEQ), True),
    ("newer timestamp wins", (BASE_MS, 5), (BASE_MS + 1, 1), True),
    ("older timestamp loses", (BASE_MS, 5), (BASE_MS - 1, 9999), False),
    ("same timestamp, higher seq wins", (BASE_MS, 5), (BASE_MS, 6), True),
    ("same timestamp, lower seq loses", (BASE_MS, 5), (BASE_MS, 4), False),
    # Redelivery after a reconnect is normal and must be a no-op, not a
    # rewrite: rewriting would refresh the TTL off a tick that is not new,
    # making a dead feed look alive for as long as it keeps repeating itself.
    ("exact duplicate loses", (BASE_MS, 5), (BASE_MS, 5), False),
    ("no-seq cannot displace a seq at the same instant", (BASE_MS, 5), (BASE_MS, NO_SEQ), False),
    ("a seq displaces no-seq at the same instant", (BASE_MS, NO_SEQ), (BASE_MS, 0), True),
    ("no-seq vs no-seq at the same instant loses", (BASE_MS, NO_SEQ), (BASE_MS, NO_SEQ), False),
    # Epoch milliseconds are compared as numbers in Python and as Lua doubles.
    # Both are exact below 2^53; this case is here so a future move to
    # microseconds (which is still fine, ~2.8e15 < 9e15) has to think about it.
    ("large timestamps stay exact", (BASE_MS, 1), (BASE_MS + 1, 1), True),
)
