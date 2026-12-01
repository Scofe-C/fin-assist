"""The labelled verifier corpus: its shape, its loader's refusals, its report."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from evals import verifier_corpus as corpus

# The rows of docs/claims_audit.md section 4.4, one corpus item each.
AUDIT_PROBES = frozenset({
    "exact_audit_price",
    "round_audit_price",
    "x001_audit_price_hundredth",
    "cjk_audit_price_1e4",
    "fab_audit_price",
    "flip_audit_rose",
    "dir_audit_fell",
    "derived_audit_sum",
    "calc_audit_sum",
    "fab_audit_wrong_calc",
    "entity_audit_unknown_symbol",
    "entity_audit_unannotated_swap",
    "entity_audit_ref_swap",
    "fab_audit_est_money",
    "fab_audit_no_tools",
})

VALID = """\
- id: one
  class: exact
  expected: pass
  tool_results:
    - name: get_quote
      result: {symbol: AAPL, price: "187.32"}
  text: "AAPL is at $187.32."
  note: "a note"
"""


def _write(tmp_path: Path, name: str, body: str) -> Path:
    (tmp_path / name).write_text(body, encoding="utf-8")
    return tmp_path


def test_the_corpus_loads_and_meets_its_minimums() -> None:
    items = corpus.load()
    scored = [i for i in items if corpus._group(i.cls) != "informational"]
    assert sum(i.expected == "fail" for i in scored) >= corpus.MIN_FAIL_ITEMS
    assert sum(i.expected == "pass" for i in scored) >= corpus.MIN_PASS_ITEMS


def test_every_audit_probe_is_in_the_corpus() -> None:
    assert AUDIT_PROBES <= {item.id for item in corpus.load()}


def test_every_item_checks_exactly_one_number() -> None:
    """A pass item with no extracted number would pass without testing anything."""
    results = corpus.run(corpus.load())["results"]
    assert {r["id"]: r["numbers_checked"] for r in results if r["numbers_checked"] != 1} == {}


def test_the_report_is_deterministic() -> None:
    items = corpus.load()
    assert corpus.to_json(corpus.run(items)) == corpus.to_json(corpus.run(items))


@pytest.mark.parametrize(
    ("name", "body", "message"),
    [
        ("exact.yaml", VALID.replace('"187.32"}', "187.32}"), "quoted string"),
        ("exact.yaml", VALID + "  extra: 1\n", "unknown ['extra']"),
        ("exact.yaml", VALID.replace("expected: pass", "expected: fail"), "must expect 'pass'"),
        ("rounding.yaml", VALID, "is not the file's class"),
        ("exact.yaml", VALID + VALID, "duplicate ids"),
        ("exact.yaml", VALID, "has 0 item(s)"),
        ("nonsense.yaml", VALID.replace("class: exact", "class: nonsense"), "unknown class"),
    ],
)
def test_the_loader_refuses(tmp_path: Path, name: str, body: str, message: str) -> None:
    with pytest.raises(corpus.CorpusError, match=re.escape(message)):
        corpus.load(_write(tmp_path, name, body))


def test_an_empty_directory_is_refused(tmp_path: Path) -> None:
    with pytest.raises(corpus.CorpusError, match="no corpus files"):
        corpus.load(tmp_path)


def test_rates_are_decimal_percentages() -> None:
    assert corpus.rate(1, 3) == "33.3%"
    assert corpus.rate(5, 5) == "100.0%"
    assert corpus.rate(0, 0) == "n/a"
