"""门禁：openapi.json 与代码生成的 schema 必须一致。

docs/blocks/03-compute-api.md:310 —— openapi.json 提交进仓库，CI 检查它与代码生成的一致。
前端 `pnpm gen:api` 从这份文件生成 TS 类型，漂移意味着前端类型是错的。

用法：
    uv run python scripts/check_openapi_drift.py            # 校验，漂移则退出 1
    uv run python scripts/check_openapi_drift.py --write    # 改完接口后重新生成
"""

from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OPENAPI_PATH = REPO_ROOT / "openapi.json"


def render(spec: dict) -> str:
    # sort_keys 让 diff 只反映真实变更，不反映 dict 插入顺序
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    sys.path.insert(0, str(REPO_ROOT))
    from app.api.main import app  # noqa: PLC0415  延迟导入：让 sys.path 先就位

    generated = render(app.openapi())

    if "--write" in argv:
        OPENAPI_PATH.write_text(generated, encoding="utf-8", newline="\n")
        print(f"OK 已写入 {OPENAPI_PATH.relative_to(REPO_ROOT)}")
        return 0

    if not OPENAPI_PATH.exists():
        print("FAIL check_openapi_drift: openapi.json 不存在")
        print("  改完接口后跑：uv run python scripts/check_openapi_drift.py --write")
        return 1

    committed = OPENAPI_PATH.read_text(encoding="utf-8")
    if committed == generated:
        paths = len(app.openapi().get("paths", {}))
        print(f"OK check_openapi_drift: {paths} 条路径，与 openapi.json 一致")
        return 0

    print("FAIL check_openapi_drift: openapi.json 与代码不一致\n")
    diff = difflib.unified_diff(
        committed.splitlines(keepends=True),
        generated.splitlines(keepends=True),
        fromfile="openapi.json (committed)",
        tofile="app.openapi() (generated)",
        n=2,
    )
    sys.stdout.writelines(diff)
    print("\n  修复：uv run python scripts/check_openapi_drift.py --write")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
