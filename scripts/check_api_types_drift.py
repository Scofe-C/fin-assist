"""Gate: frontend/lib/api-types.ts must match the committed openapi.json.

The chain is `app.openapi()` -> `openapi.json` -> `lib/api-types.ts`, and
`check_openapi_drift.py` guards the first link. This guards the second, and the
reason it has to be guarded rather than generated on demand is the Docker build:

`frontend/Dockerfile` builds with the context `./frontend`, so `../openapi.json`
does not exist inside the image and `pnpm gen:api` cannot run there. The generated
file is therefore **committed**, which makes it a file that can be stale -- and a
stale one is worse than no types at all, because `next build` keeps passing while
the frontend is typed against an endpoint shape the backend no longer returns.

Usage:
    uv run python scripts/check_api_types_drift.py            # verify
    uv run python scripts/check_api_types_drift.py --write    # regenerate

Whether this check *ran* is `check_all.py`'s decision, not this script's: without
`frontend/node_modules` there is no generator, and a script that exits 0 in that
case would report a pass for a check that did nothing. That conflation is the one
`decide_skills_gate` exists to prevent, and it is repeated here for the same reason.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND = REPO_ROOT / "frontend"
TYPES_PATH = FRONTEND / "lib" / "api-types.ts"
SPEC_PATH = REPO_ROOT / "openapi.json"


def generator() -> Path:
    name = "openapi-typescript.cmd" if os.name == "nt" else "openapi-typescript"
    return FRONTEND / "node_modules" / ".bin" / name


def generate() -> str:
    """Run the generator to stdout. Never writes, so verify cannot clobber."""
    proc = subprocess.run(
        [str(generator()), str(SPEC_PATH)],
        cwd=FRONTEND,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr or "")
        raise SystemExit(f"openapi-typescript exited {proc.returncode}")
    return proc.stdout


def main(argv: list[str]) -> int:
    if not generator().exists():
        print("FAIL check_api_types_drift: frontend/node_modules missing (pnpm install)")
        return 1

    generated = generate()

    if "--write" in argv:
        TYPES_PATH.write_text(generated, encoding="utf-8", newline="\n")
        print(f"OK wrote {TYPES_PATH.relative_to(REPO_ROOT)}")
        return 0

    if not TYPES_PATH.exists():
        print("FAIL check_api_types_drift: lib/api-types.ts does not exist")
        print("  regenerate with: uv run python scripts/check_api_types_drift.py --write")
        return 1

    # Compared with newlines normalised: the file is committed with LF per
    # .gitattributes, and the generator emits the platform's own.
    committed = TYPES_PATH.read_text(encoding="utf-8").replace("\r\n", "\n")
    if committed == generated.replace("\r\n", "\n"):
        print("OK check_api_types_drift: lib/api-types.ts matches openapi.json")
        return 0

    print("FAIL check_api_types_drift: lib/api-types.ts does not match openapi.json")
    print("  fix: uv run python scripts/check_api_types_drift.py --write")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
