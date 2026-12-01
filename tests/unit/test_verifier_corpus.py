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


def _report(fail_count: int, pass_count: int, n: int = 5) -> dict:
    return {"classes": [
        {"class": "scale_x0_01", "expected": "fail", "n": n, "count": fail_count,
         "rate": corpus.rate(fail_count, n)},
        {"class": "exact", "expected": "pass", "n": n, "count": pass_count,
         "rate": corpus.rate(pass_count, n)},
    ]}


def test_an_unchanged_or_better_report_is_no_regression() -> None:
    assert corpus.regressions(_report(4, 1), _report(4, 1)) == []
    assert corpus.regressions(_report(5, 0), _report(4, 1)) == []


def test_a_lower_catch_rate_is_a_regression() -> None:
    assert corpus.regressions(_report(3, 0), _report(4, 0)) == [
        "scale_x0_01: catch rate 60.0% < committed 80.0%"
    ]


def test_a_higher_false_positive_rate_is_a_regression() -> None:
    assert corpus.regressions(_report(5, 1), _report(5, 0)) == [
        "exact: false-positive rate 20.0% > committed 0.0%"
    ]


def test_rates_are_compared_as_fractions_when_a_class_grows() -> None:
    """4/5 caught, then 5/6 caught: a larger share, so no regression -- and 4/6 is."""
    assert corpus.regressions(_report(5, 0, n=6), _report(4, 0, n=5)) == []
    assert corpus.regressions(_report(4, 0, n=6), _report(4, 0, n=5)) != []


def test_a_class_missing_from_the_run_is_a_regression() -> None:
    current = _report(5, 0)
    current["classes"] = current["classes"][:1]
    assert corpus.regressions(current, _report(5, 0)) == [
        "exact: in the committed report, absent now"
    ]


def test_the_report_tabulates_before_and_after() -> None:
    report = corpus.run(corpus.load())
    markdown = corpus.to_markdown(report, "t", baseline=report)
    assert "## Before and after" in markdown
    assert "| `scale_x0_01` | catch_rate |" in markdown
    assert "## Before and after" not in corpus.to_markdown(report, "t")


def test_rates_are_decimal_percentages() -> None:
    assert corpus.rate(1, 3) == "33.3%"
    assert corpus.rate(5, 5) == "100.0%"
    assert corpus.rate(0, 0) == "n/a"
