"""Gate: nothing in the frontend parses a number outside `lib/money.ts`.

A JS number is an IEEE 754 double, so `0.1 + 0.2 !== 0.3`. A single `parseFloat`
quietly demotes an amount the backend computed with `Decimal` into a float, and the
error is a few cents, shows up only on particular values, and cannot be spotted by
reading the code.

Second belt beside the eslint rules in `frontend/eslint.config.mjs`, and both are
needed: eslint only sees files it can parse, while a text scan also reaches comments
and template strings. `.toNumber(` is here because it is decimal.js's own way into a
float and neither belt saw it before.

`Number` is matched on a word boundary, so the belt is about the global rather than
any identifier ending in it -- `asNumber(` and `wholeNumber(` are not parses. Without
the boundary this gate failed on six of them and stayed red across two units.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND = REPO_ROOT / "frontend"

SKIP_DIRS = {"node_modules", ".next"}
SUFFIXES = {".ts", ".tsx", ".mjs"}

# Relative to frontend/. `money.ts` is the one module allowed a JS number;
# `eslint.config.mjs` states the rule it enforces and so names the literals.
ALLOWED = {"lib/money.ts", "eslint.config.mjs"}

BANNED = re.compile(r"parseFloat|\bNumber\(|\.toNumber\(")


def sources() -> list[Path]:
    """Walk frontend/, pruning skipped directories rather than filtering after."""
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(FRONTEND):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if Path(name).suffix in SUFFIXES:
                found.append(Path(dirpath) / name)
    return found


def main() -> int:
    if not FRONTEND.is_dir():
        print("FAIL check_frontend_money: frontend/ does not exist")
        return 1

    scanned = sources()
    # A gate pointed at nothing prints PASS otherwise, which is the failure this
    # project already names in `check_frontend_token`: the empty scan fails *open*,
    # unlike a stale ALLOWED entry, which only widens what is read.
    if not scanned:
        suffixes = "/".join(sorted(SUFFIXES))
        print(f"FAIL check_frontend_money: no {suffixes} source found under frontend/")
        return 1

    hits: list[str] = []
    for path in sorted(scanned):
        rel = path.relative_to(FRONTEND).as_posix()
        if rel in ALLOWED:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if BANNED.search(line):
                hits.append(f"frontend/{rel}:{number}: {line.strip()}")

    if hits:
        print("FAIL check_frontend_money: money is always decimal.js;")
        print("  formatting goes through lib/money.ts")
        for hit in hits:
            print(f"  {hit}")
        return 1

    allowed = ", ".join(sorted(ALLOWED))
    print(
        f"OK check_frontend_money: {len(scanned)} file(s) scanned, "
        f"no parseFloat / Number( / .toNumber( outside {allowed}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
