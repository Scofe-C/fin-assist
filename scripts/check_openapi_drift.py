"""Gate: openapi.json must match what the code generates.

Block 03: openapi.json is committed and CI checks it against the code. The
frontend generates its TypeScript types from that file via `pnpm gen:api`, so
drift means the frontend's types are silently wrong.

Usage:
    uv run python scripts/check_openapi_drift.py            # verify, exit 1 on drift
    uv run python scripts/check_openapi_drift.py --write    # regenerate after an API change
"""

from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
OPENAPI_PATH = REPO_ROOT / "openapi.json"


def render(spec: dict) -> str:
    # sort_keys so the diff reflects real changes rather than dict ordering.
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str]) -> int:
    sys.path.insert(0, str(REPO_ROOT))
    from app.api.main import app  # noqa: PLC0415  deferred so sys.path is ready

    generated = render(app.openapi())

    if "--write" in argv:
        OPENAPI_PATH.write_text(generated, encoding="utf-8", newline="\n")
        print(f"OK wrote {OPENAPI_PATH.relative_to(REPO_ROOT)}")
        return 0

    if not OPENAPI_PATH.exists():
        print("FAIL check_openapi_drift: openapi.json does not exist")
        print("  regenerate with: uv run python scripts/check_openapi_drift.py --write")
        return 1

    committed = OPENAPI_PATH.read_text(encoding="utf-8")
    if committed == generated:
        paths = len(app.openapi().get("paths", {}))
        print(f"OK check_openapi_drift: {paths} path(s), matches openapi.json")
        return 0

    print("FAIL check_openapi_drift: openapi.json does not match the code\n")
    diff = difflib.unified_diff(
        committed.splitlines(keepends=True),
        generated.splitlines(keepends=True),
        fromfile="openapi.json (committed)",
        tofile="app.openapi() (generated)",
        n=2,
    )
    sys.stdout.writelines(diff)
    print("\n  fix: uv run python scripts/check_openapi_drift.py --write")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
