"""A labelled corpus for `numeric_verify.verify`: load it, run it, report the rates.

Each item is a transcript, a sentence, and the verdict the sentence deserves. A fail
class is scored by catch rate, a pass class by false-positive rate. `expected` is the
verdict the item deserves, not what the current verifier says.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from app.domain.numeric_verify import ToolReceipt, verify

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = REPO_ROOT / "evals" / "verifier_corpus"
VERIFIER_SOURCE = REPO_ROOT / "app" / "domain" / "numeric_verify.py"

# class -> group. `informational` is reported and excluded from every total.
FAIL_CLASSES: Mapping[str, str] = {
    "scale_x100_no_percent": "scale",
    "scale_x0_01": "scale",
    "scale_cjk_without_marker": "scale",
    "sign_flip_direction_word": "sign",
    "negative_unsigned_no_direction": "sign",
    "fabricated_total": "other",
    "unannotated_derived": "other",
    "entity_binding": "informational",
}
PASS_CLASSES: Mapping[str, str] = {
    "exact": "other",
    "rounding": "other",
    "percent_of_ratio": "scale",
    "cjk_scale_with_marker": "scale",
    "signed_text": "sign",
    "direction_word_matching_sign": "sign",
    "positive_unsigned": "sign",
    "annotated_calc": "other",
}

KEYS = frozenset({"id", "class", "expected", "tool_results", "text", "note"})
RECEIPT_KEYS = frozenset({"name", "result"})
MIN_PER_CLASS = 4
MIN_FAIL_ITEMS = 30
MIN_PASS_ITEMS = 30


class CorpusError(ValueError):
    """The corpus is malformed. Raised at load, never mid-run."""


@dataclass(frozen=True, slots=True)
class Item:
    id: str
    cls: str
    expected: str
    receipts: tuple[ToolReceipt, ...]
    text: str
    note: str


def load(directory: Path = CORPUS_DIR) -> list[Item]:
    """Every item in `directory/*.yaml`, in file then item order."""
    files = sorted(directory.glob("*.yaml"))
    if not files:
        raise CorpusError(f"no corpus files in {directory}")
    items: list[Item] = []
    for path in files:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise CorpusError(f"{path.name}: expected a list of items")
        items.extend(_item(path, entry) for entry in raw)
    _check_shape(items)
    return items


def _item(path: Path, entry: object) -> Item:
    where = f"{path.name}"
    if not isinstance(entry, dict):
        raise CorpusError(f"{where}: an item must be a mapping")
    keys = set(entry)
    if keys != KEYS:
        missing, unknown = sorted(KEYS - keys), sorted(keys - KEYS)
        raise CorpusError(f"{where}:{entry.get('id')}: missing {missing}, unknown {unknown}")
    where = f"{path.name}:{entry['id']}"
    cls, expected = entry["class"], entry["expected"]
    if cls != path.stem:
        raise CorpusError(f"{where}: class {cls!r} is not the file's class {path.stem!r}")
    if cls in FAIL_CLASSES:
        polarity = "fail"
    elif cls in PASS_CLASSES:
        polarity = "pass"
    else:
        raise CorpusError(f"{where}: unknown class {cls!r}")
    if expected != polarity:
        raise CorpusError(f"{where}: a {polarity} class item must expect {polarity!r}")
    for field in ("id", "text", "note"):
        if not isinstance(entry[field], str) or not entry[field].strip():
            raise CorpusError(f"{where}: {field} must be a non-empty string")
    if not isinstance(entry["tool_results"], list):
        raise CorpusError(f"{where}: tool_results must be a list")
    receipts: list[ToolReceipt] = []
    for seq, receipt in enumerate(entry["tool_results"], start=1):
        if not isinstance(receipt, dict) or set(receipt) != RECEIPT_KEYS:
            raise CorpusError(f"{where}: tool result {seq} needs exactly {sorted(RECEIPT_KEYS)}")
        _refuse_floats(receipt["result"], f"{where}: t{seq}")
        receipts.append(ToolReceipt(seq, receipt["name"], receipt["result"]))
    return Item(entry["id"], cls, expected, tuple(receipts), entry["text"], entry["note"])


def _refuse_floats(node: object, where: str) -> None:
    """A bare YAML decimal loads as a binary float; tool results carry strings."""
    if isinstance(node, dict):
        for key, child in node.items():
            _refuse_floats(child, f"{where}.{key}")
    elif isinstance(node, list):
        for index, child in enumerate(node):
            _refuse_floats(child, f"{where}.{index}")
    elif isinstance(node, float):
        raise CorpusError(f"{where}: write the number as a quoted string")


def _check_shape(items: Sequence[Item]) -> None:
    ids = [item.id for item in items]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise CorpusError(f"duplicate ids: {duplicates}")
    for cls in (*FAIL_CLASSES, *PASS_CLASSES):
        count = sum(1 for item in items if item.cls == cls)
        if count < MIN_PER_CLASS:
            raise CorpusError(f"class {cls} has {count} item(s), needs {MIN_PER_CLASS}")
    scored = [item for item in items if _group(item.cls) != "informational"]
    fails = sum(1 for item in scored if item.expected == "fail")
    passes = sum(1 for item in scored if item.expected == "pass")
    if fails < MIN_FAIL_ITEMS or passes < MIN_PASS_ITEMS:
        raise CorpusError(
            f"{fails} fail and {passes} pass item(s); needs {MIN_FAIL_ITEMS} and {MIN_PASS_ITEMS}"
        )


def _group(cls: str) -> str:
    return FAIL_CLASSES.get(cls) or PASS_CLASSES[cls]


def rate(count: int, total: int) -> str:
    """A percentage to one decimal, in Decimal."""
    if total == 0:
        return "n/a"
    return f"{(Decimal(count) * 100 / Decimal(total)).quantize(Decimal('0.1'))}%"


def verifier_digest() -> str:
    """sha256 of the verifier source with LF line endings, so both OSes agree."""
    source = VERIFIER_SOURCE.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(source).hexdigest()


def run(items: Sequence[Item]) -> dict[str, Any]:
    """Score every item. The result is plain JSON data and fully deterministic."""
    results = []
    for item in items:
        verdict = verify(item.text, item.receipts)
        observed = "pass" if verdict.passed else "fail"
        results.append({
            "id": item.id,
            "class": item.cls,
            "expected": item.expected,
            "observed": observed,
            "correct": observed == item.expected,
            "numbers_checked": verdict.numbers_checked,
            "text": item.text,
            "findings": [
                {"layer": f.layer, "severity": f.severity, "claim": f.claim, "detail": f.detail}
                for f in verdict.findings
            ],
        })

    classes = []
    for cls, group in (*FAIL_CLASSES.items(), *PASS_CLASSES.items()):
        rows = [r for r in results if r["class"] == cls]
        flagged = sum(1 for r in rows if r["observed"] == "fail")
        is_fail = cls in FAIL_CLASSES
        classes.append({
            "class": cls,
            "group": group,
            "expected": "fail" if is_fail else "pass",
            "n": len(rows),
            "metric": "catch_rate" if is_fail else "false_positive_rate",
            "count": flagged,
            "rate": rate(flagged, len(rows)),
        })

    def total(expected: str, group: str | None = None) -> dict[str, Any]:
        rows = [
            c for c in classes
            if c["expected"] == expected and c["group"] != "informational"
            and (group is None or c["group"] == group)
        ]
        n = sum(c["n"] for c in rows)
        count = sum(c["count"] for c in rows)
        return {"n": n, "count": count, "rate": rate(count, n)}

    totals = {
        "catch": {"all": total("fail"), "scale": total("fail", "scale"),
                  "sign": total("fail", "sign"), "other": total("fail", "other")},
        "false_positive": {"all": total("pass"), "scale": total("pass", "scale"),
                           "sign": total("pass", "sign"), "other": total("pass", "other")},
    }
    return {
        "verifier_sha256": verifier_digest(),
        "items": len(results),
        "totals": totals,
        "classes": classes,
        "results": results,
    }


def regressions(report: Mapping[str, Any], committed: Mapping[str, Any]) -> list[str]:
    """Each way `report` is worse than `committed`: a fail class catching a smaller
    share, a pass class flagging a larger one, or a committed class gone missing."""
    current = {c["class"]: c for c in report["classes"]}
    problems: list[str] = []
    for old in committed["classes"]:
        new = current.get(old["class"])
        if new is None:
            problems.append(f"{old['class']}: in the committed report, absent now")
            continue
        if new["n"] == 0:
            problems.append(f"{old['class']}: has no items")
            continue
        # count/n against count/n by cross-multiplication: no division, no rounding.
        ratio_new = new["count"] * old["n"]
        ratio_old = old["count"] * new["n"]
        if old["expected"] == "fail" and ratio_new < ratio_old:
            problems.append(f"{old['class']}: catch rate {new['rate']} < committed {old['rate']}")
        if old["expected"] == "pass" and ratio_new > ratio_old:
            problems.append(
                f"{old['class']}: false-positive rate {new['rate']} > committed {old['rate']}"
            )
    return problems


def to_json(report: Mapping[str, Any]) -> str:
    return json.dumps(report, indent=2, sort_keys=True, ensure_ascii=True) + "\n"


def _before_after(report: Mapping[str, Any], baseline: Mapping[str, Any]) -> list[str]:
    before = {c["class"]: c for c in baseline["classes"]}
    lines = [
        "## Before and after",
        "",
        f"Before: `numeric_verify.py` sha256 `{baseline['verifier_sha256'][:16]}`. "
        f"After: `{report['verifier_sha256'][:16]}`.",
        "",
        "| Totals | Before | After |",
        "|---|---|---|",
    ]
    for key, label in (("catch", "catch rate"), ("false_positive", "false-positive rate")):
        for group in ("scale", "sign", "other", "all"):
            b, a = baseline["totals"][key][group], report["totals"][key][group]
            lines.append(f"| {label}, {group} | {b['count']}/{b['n']} ({b['rate']}) "
                         f"| {a['count']}/{a['n']} ({a['rate']}) |")
    lines += ["", "| Class | Metric | Before | After |", "|---|---|---|---|"]
    for c in report["classes"]:
        b = before.get(c["class"])
        was = f"{b['count']}/{b['n']} ({b['rate']})" if b else "absent"
        lines.append(f"| `{c['class']}` | {c['metric']} | {was} "
                     f"| {c['count']}/{c['n']} ({c['rate']}) |")
    return [*lines, ""]


def to_markdown(
    report: Mapping[str, Any], title: str, baseline: Mapping[str, Any] | None = None
) -> str:
    totals = report["totals"]
    lines = [
        f"# {title}",
        "",
        f"`numeric_verify.py` sha256 `{report['verifier_sha256'][:16]}`, {report['items']} items.",
        "Generated by `scripts/eval_verifier_corpus.py`; do not edit by hand.",
        "",
        *(_before_after(report, baseline) if baseline is not None else []),
        "## This run",
        "",
        "| Totals | scale | sign | other | all |",
        "|---|---|---|---|---|",
    ]
    for key, label in (("catch", "catch rate (fail items)"),
                       ("false_positive", "false-positive rate (pass items)")):
        cells = [f"{totals[key][g]['count']}/{totals[key][g]['n']} ({totals[key][g]['rate']})"
                 for g in ("scale", "sign", "other", "all")]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "| Class | Expected | Group | Metric | Flagged/n | Rate |",
              "|---|---|---|---|---|---|"]
    for c in report["classes"]:
        lines.append(f"| `{c['class']}` | {c['expected']} | {c['group']} | {c['metric']} "
                     f"| {c['count']}/{c['n']} | {c['rate']} |")
    wrong = [r for r in report["results"] if not r["correct"]]
    lines += ["", f"## Misclassified ({len(wrong)})", ""]
    if not wrong:
        lines.append("None.")
    for r in wrong:
        text = r["text"].replace("|", "\\|")
        lines.append(f"- `{r['id']}` ({r['class']}): expected {r['expected']}, "
                     f"observed {r['observed']} -- {text}")
    return "\n".join(lines) + "\n"
