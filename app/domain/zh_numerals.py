"""Chinese numeric vocabulary, for reading numbers out of model prose.

This exists because `numeric_verify` has to find every number a narrative
claims, and a bilingual product's narrative writes some of them in Chinese.
"three tenths" and "two percentage points" are numeric claims exactly as much
as "30%" and "2%" are, and a whitelist check that cannot see them is not
checking the sentences users will actually read.

Everything here is a *reading* concern. Nothing in this module formats a number
for output -- that is `money.serialize`, and there is still only one of those.

## Why the characters are escaped

`scripts/check_ascii_source.py` scans `app/`, so the vocabulary cannot be
written literally. Escapes were chosen over the two alternatives on purpose:

  a data file outside the gate's scan set would work only because `schemas/` is
  not in SOURCE_ROOTS, which is an omission rather than a decision -- a table
  placed there to dodge a gate is exactly the decay the gate exists to prevent.

  `chr(0x4E07)` calls, used once already in a test, do not survive being a
  table: forty of them are unreadable and unreviewable.

An escape is a legitimate way to write a character in ASCII source, and with
the gloss column the table stays reviewable. The rule the gate is really
protecting -- comments, docstrings and identifiers are English -- is unbroken
here: what is in Chinese is data the program parses, not language it is
written in.

Every codepoint below was checked against its Unicode name rather than typed
from memory.
"""

from __future__ import annotations

from decimal import Decimal

# -- digits ---------------------------------------------------------------------

CJK_DIGITS: dict[str, int] = {
    "\u96f6": 0,  # ling, zero
    "\u3007": 0,  # the ideographic zero, used in years
    "\u4e00": 1,  # yi, one
    "\u4e8c": 2,  # er, two
    "\u4e24": 2,  # liang, two -- the counting form, as in "two percentage points"
    "\u4e09": 3,  # san, three
    "\u56db": 4,  # si, four
    "\u4e94": 5,  # wu, five
    "\u516d": 6,  # liu, six
    "\u4e03": 7,  # qi, seven
    "\u516b": 8,  # ba, eight
    "\u4e5d": 9,  # jiu, nine
}

# Positional units below the myriad. Chinese groups by four digits, not three.
CJK_SMALL_UNITS: dict[str, int] = {
    "\u5341": 10,  # shi, ten
    "\u767e": 100,  # bai, hundred
    "\u5343": 1000,  # qian, thousand
}

# Myriad scales. These are the ones that attach to an Arabic number too --
# "3.2 wan" is a perfectly ordinary way to write 32000, and a verifier that
# reads it as 3.2 is off by four orders of magnitude.
CJK_SCALES: dict[str, Decimal] = {
    "\u4e07": Decimal(10_000),  # wan, 10^4
    "\u4ebf": Decimal(100_000_000),  # yi, 10^8
}

# -- ratio words ----------------------------------------------------------------

# "cheng", one tenth. "three cheng" is 30%, and it is the single most common
# way a Chinese narrative states a large proportion.
CJK_TENTH = "\u6210"

# "ge bai fen dian", percentage point. The distinction it carries is the one
# that matters most here: a change *of* two percentage points is not a change
# *by* two percent, and conflating them is a real financial error rather than a
# rounding one.
CJK_PERCENTAGE_POINT = "\u4e2a\u767e\u5206\u70b9"

# "bai fen zhi", the prefix form: "bai fen zhi 30" is 30%.
CJK_PERCENT_PREFIX = "\u767e\u5206\u4e4b"

# "dian", the spoken decimal point, as in "three dian two" for 3.2.
CJK_DECIMAL_POINT = "\u70b9"

# "bei", times/fold. Kept as a known unit so it is not silently read as a bare
# number; not converted, because "1.5 times" is a relation, not a value.
CJK_TIMES = "\u500d"

# The approximation markers ("dayue", "yue", "jiejin", "zuoyou") are
# deliberately not listed. They would only have a caller if hedged values were
# compared with a widened tolerance, and numeric_verify explains why that rule
# cancels itself out. A vocabulary with no reader is a vocabulary nobody
# maintains, and it would read as coverage that does not exist.

# -- non-financial context ------------------------------------------------------

# Characters that make a nearby number a date, a duration or a rank rather than
# a quantity. `numeric_verify` strips these constructions before extracting,
# because a whitelist check that flags the "3" in "the past 3 months" produces
# false positives on ordinary prose -- and a verifier people switch off because
# it cries wolf verifies nothing.
CJK_DATE_UNITS = "\u5e74\u6708\u65e5"  # nian yue ri: year, month, day
CJK_DURATION_UNITS = "\u5929\u5468"  # tian zhou: day, week
CJK_QUARTER = "\u5b63\u5ea6"  # jidu, quarter
CJK_PAST = ("\u8fc7\u53bb", "\u8fd1")  # guoqu, jin: "the past", "the last"
CJK_ORDINAL_PREFIX = "\u7b2c"  # di, the ordinal marker
CJK_TOP_N = "\u524d"  # qian, "top N" when it leads a count
CJK_COUNTERS = "\u53ea\u652f\u5bb6\u4f4d"  # zhi zhi jia wei: counters for things


def parse_cjk_integer(text: str) -> int | None:
    """Read a Chinese integer. Returns None if `text` is not one.

    Handles the forms that appear in prose about money -- up to the myriad
    scales, which covers everything short of a written-out billion. The bare
    leading ten ("shi wu" for 15) is the irregular case and is why this is a
    parser rather than a lookup.

    Deliberately not a general Chinese number parser. It reads what a financial
    sentence contains; anything stranger returns None and the caller treats the
    text as prose, which is the safe direction.
    """
    if not text:
        return None

    total = 0
    section = 0
    current: int | None = None
    seen = False

    for ch in text:
        if ch in CJK_DIGITS:
            current = CJK_DIGITS[ch]
            seen = True
        elif ch in CJK_SMALL_UNITS:
            unit = CJK_SMALL_UNITS[ch]
            # "shi wu" is 15: a leading ten has an implied one in front of it.
            section += (1 if current is None else current) * unit
            current = None
            seen = True
        elif ch in CJK_SCALES:
            scale = int(CJK_SCALES[ch])
            section += current or 0
            total += section * scale
            section = 0
            current = None
            seen = True
        else:
            return None

    if not seen:
        return None
    return total + section + (current or 0)


def scale_of(text: str) -> Decimal | None:
    """The multiplier a myriad-scale suffix applies, or None."""
    return CJK_SCALES.get(text)
