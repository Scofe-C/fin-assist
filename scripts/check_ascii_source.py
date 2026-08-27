"""Gate: source files stay ASCII-only.

The codebase language is English, and that includes the tracked docs -- the
root files and everything under docs/technical/, which are the only orientation a
fresh clone gets. The rest of docs/ is untracked Chinese working material.

That split is why markdown is reached by exact path (SOURCE_FILES) rather than by
walking docs/: candidates() walks the filesystem, not git, so a docs/ root would
scan the untracked Chinese siblings and fail on every machine. The subset check in
main() is what keeps the exact-path list honest -- a tracked docs/technical file
missing from SOURCE_FILES would otherwise be skipped in silence, because an entry
naming a path that does not exist is skipped with no error.
Bilingual UI copy is a Block 06 i18n concern and has nothing to do with the
language the source is written in.

Two reasons this is a gate rather than a convention:

  1. Without enforcement "English by default" decays into a mix within
     months, and a mixed codebase is worse than either pure option -- you can
     never predict which language a given comment is in.
  2. Non-ASCII in config files is an actual, already-hit failure mode on
     Windows. import-linter and alembic read ini-style config with
     configparser, which uses the *system* default encoding -- GBK on a
     zh-CN box. A config with Chinese comments dies with UnicodeDecodeError
     and the traceback points at the config parser, not at the comment.

Usage:
    uv run python scripts/check_ascii_source.py
    uv run python scripts/check_ascii_source.py app/    # limit to a subtree
"""

from __future__ import annotations

import subprocess
import sys
import unicodedata
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# Directories whose contents are checked.
SOURCE_ROOTS = (
    "app",
    "scripts",
    "tests",
    "migrations",
    "fixtures",
    # `evals/` joins in Unit 32a, and it decides something rather than merely
    # covering a directory: the first golden cases are English, and the Chinese
    # numeric-phrasing corpus README's honesty clause promises is a separate piece
    # of work with its own measurement. Trace fixtures are written with
    # `ensure_ascii=True` -- two of the five real recordings in this repository
    # carry an em dash and a right quote, so "make the fixture readable" is the
    # obvious next edit and it would break this gate.
    "evals",
    "frontend/app",
    "frontend/lib",
    "frontend/components",
    "frontend/styles",
    "frontend/tests",
)

# These roots are enumerated rather than globbed, so a NEW top-level directory under
# `frontend/` is unscanned until somebody adds it here -- which is how the exemption
# below came to exist by omission before it was written down. `frontend/styles` was
# added with `tokens.css`; anything after it needs the same line.
#
# Deliberately NOT scanned: `frontend/messages/`, which holds the UI message
# catalogues. That is this gate's own position rather than a loophole -- the
# docstring above says bilingual UI copy is a Block 06 i18n feature with nothing to
# do with the language the source is written in, and the failure this gate exists
# for was non-ASCII in *config* files read with `configparser` on a GBK machine. A
# JSON catalogue loaded by `import` is neither source nor config. Keeping copy there
# is what lets `frontend/app` stay ASCII by construction instead of by discipline;
# the alternative was a wall of `\uXXXX` escapes, and `lib/money.ts` shows how
# unreadable that gets at one em dash.

# `.md` is deliberately absent from SOURCE_SUFFIXES below, so the SKILL.md files
# under `app/agent/skills/` are not scanned here. They are not exempt: since Unit 31
# `scripts/check_skills.py` calls `offenders()` on each one, so the rule is enforced
# by the gate that already opens those files and can name the skill in its message.
# One owner per file, and this comment is the record of which.

# Individual files outside those roots that must also stay ASCII.
SOURCE_FILES = (
    "README.md",
    "ARCHITECTURE.md",
    "UNITS.md",
    "DEPENDENCIES.md",
    "CLAUDE.md",
    # docs/technical/ is the tracked English documentation. Listed here before the
    # files exist, which is safe: a name that does not resolve is skipped.
    "docs/technical/README.md",
    "docs/technical/status.md",
    "docs/technical/operations.md",
    "docs/technical/checks.md",
    "docs/technical/layout.md",
    "docs/technical/units.md",
    "docs/technical/dependencies.md",
    "Dockerfile",
    "frontend/Dockerfile",
    "compose.dev.yml",
    "alembic.ini",
    "pyproject.toml",
    ".env.example",
    "frontend/.env.local.example",
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    ".editorconfig",
    "frontend/next.config.mjs",
    "frontend/postcss.config.mjs",
    "frontend/eslint.config.mjs",
    "frontend/vitest.config.ts",
    "frontend/tsconfig.json",
    "frontend/package.json",
    "frontend/pnpm-workspace.yaml",
    "frontend/.npmrc",
    "schemas/alert_rule.v1.json",
    ".github/workflows/ci.yml",
)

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

# Extensions worth checking inside SOURCE_ROOTS. Lockfiles and binaries are out.
SOURCE_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".mjs",
    ".css",
    ".sql",
    ".json",
    ".jsonl",
    ".yml",
    ".yaml",
    ".toml",
    ".mako",
}


def candidates(argv: list[str]) -> list[Path]:
    if len(argv) > 1:
        roots = [Path(a).resolve() for a in argv[1:]]
    else:
        roots = [REPO_ROOT / r for r in SOURCE_ROOTS]

    out: list[Path] = []
    for root in roots:
        if root.is_file():
            out.append(root)
        elif root.is_dir():
            out.extend(
                p
                for p in root.rglob("*")
                if p.is_file()
                and p.suffix in SOURCE_SUFFIXES
                and SKIP_DIRS.isdisjoint(p.parts)
            )

    if len(argv) == 1:
        out.extend(REPO_ROOT / f for f in SOURCE_FILES if (REPO_ROOT / f).is_file())

    return sorted(set(out))


def describe(ch: str) -> str:
    try:
        name = unicodedata.name(ch)
    except ValueError:
        name = "unnamed"
    return f"U+{ord(ch):04X} {name}"


def offenders(path: Path) -> list[tuple[int, int, str]]:
    hits: list[tuple[int, int, str]] = []
    text = path.read_text(encoding="utf-8")
    for lineno, line in enumerate(text.splitlines(), start=1):
        for col, ch in enumerate(line, start=1):
            # Two classes, and the second is not what this gate was written for.
            # Above 127 is the language rule. Below 32 is corruption: a control
            # character is ASCII, so it passed every check here while being
            # invisible in a diff, in a terminal and in a review. Twice in one
            # session a script writing documentation turned an intended `\b` into
            # U+0008 -- Python's escape for backspace -- and silently deleted the
            # thing the sentence was about. Tabs are excluded because `splitlines`
            # keeps them and they are legitimate in a Makefile; newlines never
            # reach here.
            if ord(ch) > 127 or (ord(ch) < 32 and ch != "\t"):
                hits.append((lineno, col, describe(ch)))
                break  # one report per line is enough to locate it
    return hits


def unlisted_tracked_docs() -> list[str]:
    """Tracked docs/technical files that SOURCE_FILES does not name.

    The allowlist is an enumeration, and an entry naming a path that does not exist
    is skipped without complaint -- which is what lets it be written before the file
    is. The same silence hides the opposite mistake, a tracked file nobody listed,
    and that one is permanent. So the list is checked against git rather than
    trusted.

    Only docs/technical is checked. The rest of docs/ is untracked by construction
    (`docs/*` plus a directory negation in .gitignore), and a file that escapes that
    would show up here as an unlisted tracked doc, which is the right failure.
    """
    out = subprocess.run(
        ["git", "ls-files", "docs/technical/*.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if out.returncode != 0:
        return []
    listed = set(SOURCE_FILES)
    return [line for line in out.stdout.splitlines() if line and line not in listed]


def main(argv: list[str]) -> int:
    violations: list[str] = []
    scanned = 0

    # Only on a whole-repo run, matching the SOURCE_FILES branch below: a call
    # naming a subtree legitimately ignores the allowlist.
    # Kept out of `violations`. It is a different failure with a different fix --
    # one says "this text is not English", the other says "this file is not being
    # checked at all" -- and reporting the second as a count of non-ASCII lines
    # sends somebody looking for a character that is not there.
    unlisted = unlisted_tracked_docs() if len(argv) == 1 else []

    for path in candidates(argv):
        scanned += 1
        try:
            for lineno, col, what in offenders(path):
                rel = path.relative_to(REPO_ROOT).as_posix()
                violations.append(f"{rel}:{lineno}:{col}: non-ASCII {what}")
        except UnicodeDecodeError as exc:
            rel = path.relative_to(REPO_ROOT).as_posix()
            violations.append(f"{rel}: not valid UTF-8 ({exc})")

    if unlisted:
        print(
            f"FAIL check_ascii_source: {len(unlisted)} tracked doc(s) "
            f"not listed in SOURCE_FILES"
        )
        print()
        for path in unlisted:
            print(f"  {path}")
        print()
        print(
            "These files are tracked but nothing checks them. "
            "Add each to SOURCE_FILES in this script."
        )
        return 1

    if violations:
        print(f"FAIL check_ascii_source: {len(violations)} line(s) with non-ASCII\n")
        for v in violations[:50]:
            print(f"  {v}")
        if len(violations) > 50:
            print(f"  ... and {len(violations) - 50} more")
        print(
            "\nThe codebase language is English, tracked docs included. "
            "Non-English text belongs only in local untracked working files, "
            "which are not part of this repository."
        )
        return 1

    print(f"OK check_ascii_source: {scanned} file(s) scanned, all ASCII")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
