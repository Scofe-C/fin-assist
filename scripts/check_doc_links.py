"""Every internal link between the tracked markdown files must resolve.

`ARCHITECTURE.md` section 8 is an index: each row names a change and links to that
row's own section in `docs/technical/dependencies.md`. Most of the internal links in
this repo are those rows, and until this gate existed nothing checked any of them.
Renaming a heading, or shortening a row, broke the link with no error and no failing
test, and the reader who followed it landed at the top of a four-thousand-line file
rather than at the paragraph the row promised.

That is this project's usual failure shape: a dead anchor still renders as a link,
so the broken thing looks exactly like the working thing.

External URLs are left alone, because a gate that makes network calls fails for
reasons that are not ours.

A heading generally need not be linked at all -- an unreferenced section is a section
read on its own. `dependencies.md` is the one exception, which is what `index_coverage`
adds: that file's contract is one `##` per indexed row, so a section no row reaches is
a section a reader cannot arrive at. Resolution and coverage are two halves of one
rename. The first says the row still points at a heading; only the second notices that
the heading moved and the row was left behind.

Anchors resolve by GitHub's own slug rule, because that is what the reader's browser
will do: take the heading's rendered text, lowercase it, drop everything that is not
a letter, a digit, a space, a hyphen or an underscore, and turn spaces into hyphens.
Repeated headings take the `-1`, `-2` suffixes GitHub appends, which is how the
second and later `### Not yet` in `docs/technical/status.md` are reachable at all.

Fenced code blocks are skipped on both sides. A `#` inside a fence is a shell
comment and not a heading, and a link inside one is an example rather than a
promise.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

FENCE = re.compile(r"^\s{0,3}(?:`{3,}|~{3,})")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
LINK = re.compile(r"\[[^\[\]]*\]\(([^()\s]+)\)")

# Emphasis and inline code are markup: GitHub slugs the *rendered* text, so
# `**seven**` is `seven` and a backtick contributes nothing.
MARKUP = re.compile(r"(\*{1,3}|~{2}|`+)")
DROPPED = re.compile(r"[^a-z0-9 _-]")


def slugify(text: str) -> str:
    text = MARKUP.sub("", text)
    text = DROPPED.sub("", text.lower())
    return text.replace(" ", "-")


def body_lines(path: Path) -> list[str]:
    """The file's lines with fenced regions blanked, so offsets still line up."""
    out: list[str] = []
    fenced = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE.match(line):
            fenced = not fenced
            out.append("")
            continue
        out.append("" if fenced else line)
    return out


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    for line in body_lines(path):
        match = HEADING.match(line)
        if match is None:
            continue
        slug = slugify(match.group(2))
        if not slug:
            continue
        n = seen.get(slug, 0)
        seen[slug] = n + 1
    return {slug if n == 0 else f"{slug}-{n}" for slug, count in seen.items() for n in range(count)}


# The index, and the one file it indexes. Section 8's rows are the index and every
# `##` below is one row's section. Both are relative paths rather than literals so a
# test can point the check at a pair it built.
INDEX = "ARCHITECTURE.md"
INDEXED = "docs/technical/dependencies.md"
INDEX_SECTION = re.compile(r"^## 8\.\s")
INDEX_SECTION_END = re.compile(r"^## 9\.\s")


def index_rows() -> list[str]:
    """The data rows of the index's section 8, in file order.

    Counted from the header separator, so the header itself is not a row: the count
    goes into the OK line and an index one longer than the table is a wrong claim.
    """
    lines = body_lines(REPO_ROOT / INDEX)
    start = next((i for i, line in enumerate(lines) if INDEX_SECTION.match(line)), None)
    if start is None:
        return []
    rest = lines[start + 1 :]
    end = next((i for i, line in enumerate(rest) if INDEX_SECTION_END.match(line)), len(rest))
    separator = next((i for i, line in enumerate(rest[:end]) if line.startswith("|--")), None)
    if separator is None:
        return []
    return [line for line in rest[separator + 1 : end] if line.startswith("| ")]


def index_coverage() -> int:
    """Every `##` in the indexed file must be reached by exactly one index row."""
    index, indexed = REPO_ROOT / INDEX, REPO_ROOT / INDEXED
    if not index.exists() or not indexed.exists():
        print(f"FAIL {INDEX} and {INDEXED} must both exist for the index to be checked")
        return 1
    rows = index_rows()
    if not rows:
        # Without this branch a missing table reports every section as an orphan,
        # which reads as a hundred defects instead of the one that is really there.
        print(f"FAIL {INDEX} has no section 8 table, so nothing indexes {INDEXED}")
        return 1

    target = re.escape(Path(INDEXED).name)
    referenced: dict[str, int] = {}
    for row in rows:
        for anchor in re.findall(rf"{target}#([^)\s]+)", row):
            referenced[anchor] = referenced.get(anchor, 0) + 1

    failures = 0
    for line in body_lines(indexed):
        match = HEADING.match(line)
        if match is None or len(match.group(1)) != 2:
            continue
        count = referenced.get(slugify(match.group(2)), 0)
        if count != 1:
            reached = "no row" if count == 0 else f"{count} rows"
            print(f"FAIL {INDEXED} '## {match.group(2)}' is reached by {reached} of section 8")
            failures += 1
    if failures:
        print(f"\n{failures} section(s) out of step with the index")
    return failures


def tracked_markdown() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files", "*.md"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [REPO_ROOT / line for line in out.stdout.splitlines() if line]


def main() -> int:
    files = tracked_markdown()
    if not files:
        # The boring half: an empty file list checks nothing and would pass.
        print("FAIL no tracked markdown files found")
        return 1

    cache: dict[Path, set[str]] = {}
    failures = 0
    checked = 0

    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        for number, line in enumerate(body_lines(path), start=1):
            for target in LINK.findall(line):
                if "://" in target or target.startswith("mailto:"):
                    continue
                file_part, _, anchor = target.partition("#")
                dest = path.parent / file_part if file_part else path
                if not dest.exists():
                    print(f"FAIL {rel}:{number} links to {file_part}, which does not exist")
                    failures += 1
                    continue
                if not anchor:
                    checked += 1
                    continue
                dest = dest.resolve()
                if dest not in cache:
                    cache[dest] = anchors(dest)
                checked += 1
                if anchor not in cache[dest]:
                    where = file_part or "this file"
                    print(
                        f"FAIL {rel}:{number} links to #{anchor}, "
                        f"which no heading in {where} produces"
                    )
                    failures += 1

    if failures:
        print(f"\n{failures} dead link(s)")
        return 1

    if index_coverage():
        return 1

    print(
        f"OK {checked} internal links across {len(files)} tracked markdown files, "
        f"and every section of {INDEXED} is reached by exactly one index row"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
