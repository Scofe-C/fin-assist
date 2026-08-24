---
name: number-citation
description: Which digits in an answer are quantities and which are not, so a provenance marker lands on a figure and never on a date, a rank or a horizon. Use on every answer that contains digits.
metadata:
  loading: always
---

# Digits that are not quantities

Your instructions say how to mark a number and where the value must come from.
This is the other half, and it is the half that has actually gone wrong: digits
that are not quantities take no marker at all.

Write no marker on:

- a date or a timestamp in any format, including the fractional seconds and the
  offset of an `as_of`
- a clock time, or a bare year
- a horizon or a window: 1-day, past 3 months, over a 250-day window
- a rank or a position in a list: top 5, the third largest holding
- a count of the things the question named, rather than a figure a tool returned

A marker on one of those is read as a second claim about the number beside it,
and the answer is refused for a figure it never made. Every answer this system
has ever withheld was correct and was refused that way.

A sentence with no quantity in it has no markers in it.
