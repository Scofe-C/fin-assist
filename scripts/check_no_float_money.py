"""门禁：禁止 float 处理金额。

CLAUDE.md Do Not：
    禁止 float 处理金额。`float(` 只允许出现在 domain/risk_model.py，
    其他任何文件出现即 CI 失败。

实现用 AST 而非 grep：grep 会被注释、字符串、以及本脚本自身的说明文字误伤
（本文件就提到了十几次 "float"，grep 版本会把门禁自己判死）。

检出三类：
  1. float(...) 调用
  2. 形参 / 返回值 / 变量的 float 注解
  3. 容器注解里的 float，如 list[float] / dict[str, float]

用法：
    uv run python scripts/check_no_float_money.py          # 全仓扫描
    uv run python scripts/check_no_float_money.py app/     # 限定路径
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# 唯一允许清单。见 docs/blocks/03-compute-api.md:140。
# 按路径写，不校验文件是否已存在——它在 Block 03 才诞生。
ALLOWLIST = {
    "app/domain/risk_model.py",
}

# 不扫的目录：第三方代码与构建产物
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
                self.hits.append((sub.lineno, sub.col_offset, f"{what} 注解为 float"))

    def visit_Call(self, node: ast.Call) -> None:
        if isinstance(node.func, ast.Name) and node.func.id == BANNED_NAME:
            self.hits.append((node.lineno, node.col_offset, "调用 float()"))
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self._scan_annotation(node.annotation, "变量")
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
            self._scan_annotation(arg.annotation, f"参数 {arg.arg}")
        self._scan_annotation(node.returns, "返回值")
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
            violations.append(f"{rel}:{exc.lineno}: 无法解析（{exc.msg}）")
            continue
        finder = FloatFinder()
        finder.visit(tree)
        for lineno, col, why in finder.hits:
            violations.append(f"{rel}:{lineno}:{col}: {why}")

    if violations:
        print(f"FAIL check_no_float_money: {len(violations)} 处违规\n")
        for v in violations:
            print(f"  {v}")
        print(f"\n唯一允许清单：{', '.join(sorted(ALLOWLIST))}")
        print("金额一律用 Decimal；出口转换用 Decimal(repr(x))，绝不 Decimal(x)。")
        return 1

    print(f"OK check_no_float_money: 扫描 {scanned} 个文件，零违规")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
