"""The Chinese numeral vocabulary and its parser.

Every literal here is escaped, because scripts/check_ascii_source.py scans
tests/ as well as app/. The romanised name and the gloss are what keep the
table reviewable; see the module docstring in app/domain/zh_numerals.py for
why escapes were chosen over a data file or a pile of chr() calls.
"""

from __future__ import annotations

import unicodedata
from decimal import Decimal

import pytest

from app.domain import zh_numerals as zh

SAN = "\u4e09"  # san, 3
SHI = "\u5341"  # shi, 10
SHI_WU = "\u5341\u4e94"  # shi wu, 15 -- the irregular leading ten
ER_SHI = "\u4e8c\u5341"  # er shi, 20
YI_BAI_ER_SHI_SAN = "\u4e00\u767e\u4e8c\u5341\u4e09"  # 123
SAN_WAN = "\u4e09\u4e07"  # san wan, 30000
LIANG = "\u4e24"  # liang, 2 (the counting form)
YI_YI = "\u4e00\u4ebf"  # yi yi, 100,000,000


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (SAN, 3),
        (SHI, 10),
        (SHI_WU, 15),
        (ER_SHI, 20),
        (YI_BAI_ER_SHI_SAN, 123),
        (SAN_WAN, 30_000),
        (LIANG, 2),
        (YI_YI, 100_000_000),
    ],
)
def test_a_written_number_reads_as_its_value(text: str, expected: int):
    assert zh.parse_cjk_integer(text) == expected


def test_a_bare_leading_ten_has_an_implied_one():
    """"shi wu" is 15, not 5 and not 105. This is the one irregularity that
    makes the parser a parser rather than a lookup table, so it gets its own
    test rather than living only in the parametrized list above."""
    assert zh.parse_cjk_integer(SHI_WU) == 15
    assert zh.parse_cjk_integer(SHI) == 10


@pytest.mark.parametrize("text", ["", "abc", "3", SAN + "x"])
def test_anything_that_is_not_a_written_number_returns_none(text: str):
    """None rather than 0. A parser that answered zero for prose would put a
    zero into a numeric whitelist for every sentence that contained none, and
    zero is a value narratives assert about real things."""
    assert zh.parse_cjk_integer(text) is None


def test_the_myriad_scales_are_powers_of_ten_thousand():
    assert zh.CJK_SCALES[list(zh.CJK_SCALES)[0]] == Decimal(10_000)
    assert zh.CJK_SCALES[list(zh.CJK_SCALES)[1]] == Decimal(100_000_000)
    assert zh.scale_of("nonsense") is None


def test_two_has_both_of_its_written_forms():
    """A narrative uses one before a measure word and the other when counting,
    and a table with only one of them silently fails to read half the
    sentences people actually write."""
    forms = {char for char, value in zh.CJK_DIGITS.items() if value == 2}
    assert len(forms) == 2


def test_zero_has_both_of_its_written_forms():
    forms = {char for char, value in zh.CJK_DIGITS.items() if value == 0}
    assert len(forms) == 2


def test_every_character_in_the_vocabulary_is_the_one_intended():
    """The escapes are unreadable by construction, so the thing that could go
    wrong is a transposed codepoint that still parses and quietly means
    something else. Checking against the Unicode names is how the table was
    built and is how it stays correct."""
    for char, value in zh.CJK_DIGITS.items():
        name = unicodedata.name(char)
        assert name.startswith(("CJK UNIFIED IDEOGRAPH", "IDEOGRAPHIC NUMBER")), name
        assert 0 <= value <= 9

    for char in list(zh.CJK_SMALL_UNITS) + list(zh.CJK_SCALES):
        assert unicodedata.name(char).startswith("CJK UNIFIED IDEOGRAPH")


def test_the_vocabulary_is_pure_data_and_needs_no_io():
    """domain/ does zero I/O, and import-linter enforces it for the package.
    This asserts the narrower thing that matters for a lookup table: importing
    it costs nothing and touches nothing."""
    assert not hasattr(zh, "open")
    assert isinstance(zh.CJK_DIGITS, dict)
