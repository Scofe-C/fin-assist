"""门禁自身的用例。

00-index.md:72 —— 新增一道防线（任何 block）→ 必须同时加一个 adversarial 用例。
没有测试守着的防线等于不存在。这里守的是「门禁真的会拦」，
以及「门禁不会被注释和字符串误伤」。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from check_no_float_money import FloatFinder  # noqa: E402
from check_skills import estimate_tokens, split_frontmatter  # noqa: E402


def hits(source: str) -> list[str]:
    finder = FloatFinder()
    finder.visit(ast.parse(source))
    return [why for _, _, why in finder.hits]


def test_catches_float_call():
    assert hits("x = float('1.5')") == ["调用 float()"]


def test_catches_float_annotations_everywhere():
    src = (
        "def f(a: float, *, b: float = 0, **kw: float) -> float:\n"
        "    c: float = 0\n"
        "    return c\n"
    )
    assert len(hits(src)) == 5


def test_catches_float_nested_in_container_annotation():
    assert hits("def f() -> list[float]: ...")
    assert hits("def f(x: dict[str, float]) -> None: ...")


def test_ignores_float_in_comments_and_strings():
    """这条是本门禁选 AST 而非 grep 的全部理由。"""
    src = "# float( is banned here\nMSG = 'do not use float( for money'\n"
    assert hits(src) == []


def test_ignores_decimal_usage():
    src = "from decimal import Decimal\nx = Decimal(repr(1.5))\n"
    assert hits(src) == []


def test_gate_script_itself_would_pass():
    """门禁脚本自身提到十几次 float，grep 版本会把自己判死。"""
    source = (REPO_ROOT / "scripts" / "check_no_float_money.py").read_text(encoding="utf-8")
    assert "float(" in source, "前提：脚本文本里确实出现了 float("
    assert hits(source) == []


def test_frontmatter_split():
    meta, body = split_frontmatter("---\nname: a-b\nx-loading: always\n---\nbody text\n")
    assert meta == {"name": "a-b", "x-loading": "always"}
    assert body.strip() == "body text"


def test_frontmatter_missing_returns_none():
    assert split_frontmatter("no frontmatter here") is None
    assert split_frontmatter("---\nname: a\n") is None


def test_token_estimate_counts_cjk_heavier_than_ascii():
    # 近似而非精确：CJK 约 1 字符/token，ASCII 约 4 字符/token
    assert estimate_tokens("中" * 100) > estimate_tokens("a" * 100)
    assert estimate_tokens("a" * 400) == 100
