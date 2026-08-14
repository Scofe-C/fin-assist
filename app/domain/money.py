"""The single serialization entry point for decimal values crossing a boundary.

ARCHITECTURE.md fixes the pair: `format(d.normalize(), 'f')` on the way out. Both
halves matter and they are only correct together --

  normalize()  strips trailing zeros so that two Decimals that compare equal
               always produce the same string. Without it Decimal('1.50') and
               Decimal('1.5') serialize differently, and any consumer keying,
               hashing or diffing on the string sees two distinct values for
               one number.
  format 'f'   forbids scientific notation. normalize() alone turns
               Decimal('100.00') into Decimal('1E+2'), and str() of that is
               '1E+2' -- which JavaScript's Number() would parse, but which no
               human reviewing an alert email would recognise as a price.

Living in domain/ means everything can call it: store, api, agent tools. There
is deliberately no second implementation anywhere.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation


class NotFiniteError(ValueError):
    """A NaN or infinite Decimal reached a serialization boundary.

    Decimal('NaN') is a perfectly legal Decimal, and it serializes to the
    string 'NaN' without complaint. That string then sits in Redis or JSON
    looking like data. Whatever produced it was already broken; the value of
    failing here is that the traceback points at the producer rather than at
    whoever read it back three hops later.
    """


def serialize(value: Decimal) -> str:
    if not value.is_finite():
        raise NotFiniteError(f"refusing to serialize a non-finite Decimal: {value!r}")
    return format(value.normalize(), "f")


def parse(text: str) -> Decimal:
    """Inverse of serialize. Rejects anything serialize could not have produced."""
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"not a decimal: {text!r}") from exc
    if not value.is_finite():
        raise NotFiniteError(f"not a finite decimal: {text!r}")
    return value
