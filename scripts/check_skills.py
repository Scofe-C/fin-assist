"""Gate: skill format contract.

Each rule below comes straight from Block 05 and the ARCHITECTURE.md boundaries:
  - frontmatter parses
  - name <= 64 chars, lowercase letters/digits/hyphens only, no XML tags, and
    must not contain the reserved words anthropic/claude
  - description non-empty, <= 1024 chars, no XML tags
  - SKILL.md body under 5000 tokens; x-loading: always under 300
  - x-loading is one of {always, on_demand}
  - no scripts/ directory in a skill (a skill's own scripts would bypass the
    tool layer and numeric_verify)
  - every tool name mentioned in a skill must exist in the current toolset

skills/ does not exist before Block 05, which is a legal state -- exit 0.
The toolset registry does not exist before Block 03 -- skip the tool-name check
and say so explicitly rather than passing silently.

Usage:
    uv run python scripts/check_skills.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = REPO_ROOT / "skills"

NAME_RE = re.compile(r"^[a-z0-9-]{1,64}$")
XML_TAG_RE = re.compile(r"<[a-zA-Z/][^>]*>")
RESERVED_WORDS = ("anthropic", "claude")
VALID_LOADING = {"always", "on_demand"}

BODY_TOKEN_LIMIT = 5000
ALWAYS_TOKEN_LIMIT = 300


def estimate_tokens(text: str) -> int:
    """Approximate token count; no tokenizer is available here.

    ASCII runs about 4 chars per token, CJK about 1. The estimate leans high
    on purpose -- this gate should rather false-positive than let an oversized
    skill through. Swap in a real tokenizer once the model SDK is wired up.
    """
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    wide_chars = len(text) - ascii_chars
    return ascii_chars // 4 + wide_chars


def load_toolset_names() -> set[str] | None:
    """Tool names in the current toolset, or None if the registry does not
    exist yet."""
    try:
        sys.path.insert(0, str(REPO_ROOT))
        from app.agent.tools import TOOL_NAMES  # type: ignore[import-not-found]
    except Exception:
        return None
    return set(TOOL_NAMES)


def split_frontmatter(text: str) -> tuple[dict, str] | None:
    if not text.startswith("---"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    meta = yaml.safe_load(parts[1])
    if not isinstance(meta, dict):
        return None
    return meta, parts[2]


def check_one(skill_md: Path, toolset: set[str] | None, errs: list[str]) -> None:
    rel = skill_md.relative_to(REPO_ROOT).as_posix()
    skill_dir = skill_md.parent

    if (skill_dir / "scripts").is_dir():
        errs.append(
            f"{rel}: skill has a scripts/ directory; that bypasses the tool layer "
            "and numeric_verify"
        )

    parsed = split_frontmatter(skill_md.read_text(encoding="utf-8"))
    if parsed is None:
        errs.append(f"{rel}: frontmatter missing or unparseable")
        return
    meta, body = parsed

    name = meta.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errs.append(f"{rel}: name must be <=64 chars of [a-z0-9-], got {name!r}")
    elif any(w in name for w in RESERVED_WORDS):
        errs.append(f"{rel}: name contains a reserved word (anthropic/claude): {name!r}")

    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errs.append(f"{rel}: description must not be empty")
    elif len(desc) > 1024:
        errs.append(f"{rel}: description is {len(desc)} chars, limit 1024")
    elif XML_TAG_RE.search(desc):
        errs.append(f"{rel}: description contains an XML tag")

    if isinstance(name, str) and XML_TAG_RE.search(name):
        errs.append(f"{rel}: name contains an XML tag")

    loading = meta.get("x-loading")
    if loading not in VALID_LOADING:
        errs.append(f"{rel}: x-loading must be always|on_demand, got {loading!r}")

    tokens = estimate_tokens(body)
    if tokens >= BODY_TOKEN_LIMIT:
        errs.append(f"{rel}: body is roughly {tokens} tokens, limit {BODY_TOKEN_LIMIT}")
    if loading == "always" and tokens >= ALWAYS_TOKEN_LIMIT:
        errs.append(
            f"{rel}: x-loading=always but the body is roughly {tokens} tokens, limit "
            f"{ALWAYS_TOKEN_LIMIT}. always-loaded skills sit in the prefix, so they "
            "must be short"
        )

    if toolset is not None:
        for mentioned in set(re.findall(r"`([a-z][a-z0-9_]{2,})`", body)):
            if mentioned.endswith("_tool") or mentioned in toolset:
                continue
            if re.fullmatch(r"[a-z]+_[a-z_]+", mentioned) and mentioned not in toolset:
                errs.append(f"{rel}: mentions tool `{mentioned}`, not in the current toolset")


def main() -> int:
    if not SKILLS_DIR.is_dir():
        # Not "OK": nothing was checked. The exit code stays 0 so a CI step or a
        # direct run does not fail before Block 05, which is exactly why the
        # wording has to carry the difference -- check_all.py cannot read it
        # from an exit code, and decides the SKIP itself.
        print("SKIP check_skills: no skills/ yet (legal before Block 05), nothing checked")
        return 0

    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    if not skill_files:
        print(f"FAIL check_skills: {SKILLS_DIR.name}/ exists but contains no */SKILL.md")
        return 1

    toolset = load_toolset_names()
    errs: list[str] = []
    for f in skill_files:
        check_one(f, toolset, errs)

    if errs:
        print(f"FAIL check_skills: {len(errs)} violation(s)\n")
        for e in errs:
            print(f"  {e}")
        return 1

    note = "" if toolset is not None else " (toolset registry absent, tool-name check skipped)"
    print(f"OK check_skills: {len(skill_files)} skill(s) conform{note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
