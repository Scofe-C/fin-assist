"""Gate: the internal API token is read in exactly one frontend module.

`INTERNAL_API_TOKEN` is the shared secret between the BFF and FastAPI, and Block 06
is explicit that it must never reach the browser. Next.js makes that easy to break
by accident in two ways, and both are quiet:

- a module that reads it can be pulled into a client component by one import, and
  the value ends up in a bundle a browser downloads
- a `NEXT_PUBLIC_` prefix inlines it deliberately, which is the same outcome
  arrived at by a different mistake

`lib/server/api.ts` starts with `import "server-only"`, so the first case is a
build error there. This gate is about the second and about scope creep: the more
modules read the variable, the more places `server-only` has to be remembered. One
reader is checkable; several is a convention.

Comments and documentation may name the variable freely -- what is checked is a
*read*.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND = REPO_ROOT / "frontend"

# The one module allowed to read it, relative to frontend/.
ALLOWED = "lib/server/api.ts"

SKIP_DIRS = {"node_modules", ".next", ".turbo"}
SUFFIXES = {".ts", ".tsx", ".mjs", ".js", ".jsx"}

# A read, not a mention: process.env.NAME, process.env["NAME"], env.NAME.
READ = re.compile(r"""(?:process\.)?env\s*(?:\.\s*|\[\s*['"])INTERNAL_API_TOKEN""")
PUBLIC = re.compile(r"NEXT_PUBLIC_[A-Z_]*TOKEN")


def sources() -> list[Path]:
    """Walk frontend/, pruning as we go rather than filtering afterwards.

    `rglob("*")` and a filter is the obvious version and took 20 seconds, because
    it enumerates every file in `node_modules` before discarding it. A gate that
    slow stops being run, which is the reasoning `check_all.py` already applies to
    the e2e tier. `os.walk` lets the directory be skipped instead of visited.
    """
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(FRONTEND):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if Path(name).suffix in SUFFIXES:
                found.append(Path(dirpath) / name)
    return found


def main() -> int:
    if not FRONTEND.is_dir():
        print("FAIL check_frontend_token: frontend/ does not exist")
        return 1

    readers: list[str] = []
    public: list[str] = []
    for path in sources():
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(FRONTEND).as_posix()
        if READ.search(text):
            readers.append(rel)
        if PUBLIC.search(text):
            public.append(rel)

    problems = []
    if public:
        problems.append(
            "a NEXT_PUBLIC_ token name appears in: "
            + ", ".join(sorted(public))
            + " -- that prefix inlines the value into the browser bundle"
        )
    unexpected = sorted(set(readers) - {ALLOWED})
    if unexpected:
        problems.append(
            "INTERNAL_API_TOKEN is read outside " + ALLOWED + ": " + ", ".join(unexpected)
        )
    if ALLOWED not in readers:
        problems.append(
            f"{ALLOWED} no longer reads INTERNAL_API_TOKEN; if the reader moved, "
            "move ALLOWED with it rather than leaving this gate pointed at nothing"
        )

    if problems:
        print("FAIL check_frontend_token:")
        for problem in problems:
            print(f"  {problem}")
        return 1

    print(f"OK check_frontend_token: read only in {ALLOWED} ({len(sources())} file(s) scanned)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
