"""What `scripts/*.py` publish through `--help`, read out of the source.

Read with `ast` rather than by importing or running anything: most of these scripts
open a database or a socket at import time, and the claims here are about the
`ArgumentParser` call, which is visible without executing it.

Two claims, and they fail in opposite ways. A whole module docstring rendered by the
default `HelpFormatter` collapses to one wall with its literal `**` and backticks in
it; a first-line description that reflows onto a blank line becomes empty with no
error at all.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _parser_calls(tree: ast.Module) -> list[ast.Call]:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "ArgumentParser"
    ]


def _keyword(call: ast.Call, name: str) -> ast.expr | None:
    for kw in call.keywords:
        if kw.arg == name:
            return kw.value
    return None


def _is_whole_doc(node: ast.expr | None) -> bool:
    return isinstance(node, ast.Name) and node.id == "__doc__"


def _is_first_line_of_doc(node: ast.expr | None) -> bool:
    """`__doc__.splitlines()[0]` and nothing else."""
    if not isinstance(node, ast.Subscript):
        return False
    call = node.value
    return (
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "splitlines"
        and _is_whole_doc(call.func.value)
    )


def _sources() -> list[tuple[str, str, ast.Module]]:
    out = []
    for path in sorted(SCRIPTS.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        out.append((path.name, src, ast.parse(src)))
    return out


PUBLISHERS = [
    (name, src, tree)
    for name, src, tree in _sources()
    if any(
        _is_whole_doc(_keyword(call, "description"))
        or _is_first_line_of_doc(_keyword(call, "description"))
        for call in _parser_calls(tree)
    )
]


def test_there_are_publishers_to_check() -> None:
    """Or every parametrized test below passes over an empty list."""
    assert len(PUBLISHERS) >= 14


@pytest.mark.parametrize("name,src,tree", PUBLISHERS, ids=[p[0] for p in PUBLISHERS])
def test_a_published_docstring_is_not_empty(name: str, src: str, tree: ast.Module) -> None:
    doc = ast.get_docstring(tree, clean=False)
    assert doc, f"{name} passes __doc__ to argparse and has no module docstring"
    assert doc.splitlines()[0].strip(), (
        f"{name} publishes its docstring's first line, which is blank -- "
        "argparse would print an empty description and not raise"
    )


@pytest.mark.parametrize("name,src,tree", PUBLISHERS, ids=[p[0] for p in PUBLISHERS])
def test_a_whole_docstring_gets_a_raw_formatter(name: str, src: str, tree: ast.Module) -> None:
    for call in _parser_calls(tree):
        if not _is_whole_doc(_keyword(call, "description")):
            continue
        formatter = _keyword(call, "formatter_class")
        assert isinstance(formatter, ast.Attribute) and formatter.attr in (
            "RawDescriptionHelpFormatter",
            "RawTextHelpFormatter",
        ), (
            f"{name} passes its whole module docstring as the description, so it needs "
            "formatter_class=argparse.RawDescriptionHelpFormatter -- the default one "
            "collapses every newline and prints one wall of text"
        )
