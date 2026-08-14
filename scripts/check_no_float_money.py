"""Gate: no float for money.

ARCHITECTURE.md, "Money and numbers":
    No float for money. `float(` may appear only in domain/risk_model.py;
    anywhere else it fails CI.

Implemented with the AST rather than grep. A grep gate would be tripped by
comments, string literals, and this file's own explanatory text -- this module
mentions "float" a dozen times and a grep version would fail on itself.

Three things are caught:
  1. float(...) calls
  2. float annotations on parameters, returns and variables
  3. float nested inside container annotations, e.g. list[float], dict[str, float]

Note this is stricter than the letter of the rule, which only names the call.
The annotation check is the point though: `def price(...) -> float` is exactly
the signature that lets float money spread. Durations should be int or
timedelta, which costs nothing.

Usage:
    uv run python scripts/check_no_float_money.py          # whole repo
    uv run python scripts/check_no_float_money.py app/     # limit to a subtree
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# The one and only allowlist entry. Written as a path and not checked for
# existence -- that module is born in Block 03.
ALLOWLIST = {
    "app/domain/risk_model.py",
}

# Third-party code and build output.
SKIP_DIRS = {
    ".git",
    ".venv",
    ".ruff_cache",
    ".pytest_cache",
    "__pycache__",
    "node_modules",
    ".next",
    "htmlcov",
}

BANNED_NAME = "float"


class FloatFinder(ast.NodeVisitor):
    def __init__(self) -> None:
        self.hits: list[tuple[int, int, str]] = []

    def _scan_annotation(self, node: ast.expr | None, what: str) -> None:
        if node is None:
            return
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id == BANNED_NAME:
                self.hits.append((sub.lineno, sub.col_offset, f"{what} annotated float"))

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == BANNED_NAME:
            self.hits.append((node.lineno, node.col_offset, "float() call"))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._scan_annotation(node.annotation, "variable")
        self.generic_visit(node)

    def _visit_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        args = node.args
        every_arg = [
            *args.posonlyargs,
            *args.args,
            *args.kwonlyargs,
            *([args.vararg] if args.vararg else []),
            *([args.kwarg] if args.kwarg else []),
        ]
        for arg in every_arg:
            self._scan_annotation(arg.annotation, f"parameter {arg.arg}")
        self._scan_annotation(node.returns, "return value")
        self.generic_visit(node)

    visit_FunctionDef = _visit_func
    visit_AsyncFunctionDef = _visit_func


def iter_python_files(roots: list[Path]) -> list[Path]:
    out: list[Path] = []
    for root in roots:
        if root.is_file() and root.suffix == ".py":
            out.append(root)
            continue
        for path in root.rglob("*.py"):
            if SKIP_DIRS.isdisjoint(path.parts):
                out.append(path)
    return sorted(out)


def main(argv: list[str]) -> int:
    roots = [Path(a).resolve() for a in argv[1:]] or [REPO_ROOT]
    violations: list[str] = []
    scanned = 0

    for path in iter_python_files(roots):
        rel = path.relative_to(REPO_ROOT).as_posix()
        if rel in ALLOWLIST:
            continue
        scanned += 1
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError as exc:
            violations.append(f"{rel}:{exc.lineno}: cannot parse ({exc.msg})")
            continue
        finder = FloatFinder()
        finder.visit(tree)
        for lineno, col, why in finder.hits:
            violations.append(f"{rel}:{lineno}:{col}: {why}")

    if violations:
        print(f"FAIL check_no_float_money: {len(violations)} violation(s)\n")
        for v in violations:
            print(f"  {v}")
        print(f"\nAllowlist: {', '.join(sorted(ALLOWLIST))}")
        print("Money is always Decimal. Convert at the boundary with Decimal(repr(x)),")
        print("never Decimal(x).")
        return 1

    print(f"OK check_no_float_money: {scanned} file(s) scanned, no violations")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
