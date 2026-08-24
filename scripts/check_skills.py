"""Gate: skill format contract.

Each rule below comes from the Agent Skills specification, from Block 05, or from
the ARCHITECTURE.md boundaries -- and which of the three matters, so the three are
labelled here rather than blended:

From the **specification**, read directly in Unit 31 (`agentskills.io`):
  - frontmatter parses; `name` and `description` are the only required fields
  - `name` is 1-64 characters of `[a-z0-9-]`, must not start or end with a
    hyphen, must not contain consecutive hyphens, and **must match the parent
    directory name**
  - `description` is 1-1024 characters and non-empty
  - the body is recommended under 5000 tokens

From **Block 05**, this project's own design:
  - `metadata.loading` is `always` or `on_demand`; an `always` skill's body sits
    in the cached prefix, so it is capped at 300 tokens -- and so is the **sum**
    of them, because three 250-token skills sit in the prefix as heavily as one
    750-token one
  - every tool name and every result field a SKILL.md mentions must exist

From **ARCHITECTURE.md**:
  - no `scripts/` directory in a skill; a skill's own script would bypass the
    tool layer and `numeric_verify`
  - English ASCII, like the rest of `app/`

Two rules here are **stricter than the specification** and are kept knowingly:
the reserved words `anthropic` and `claude` (a Claude platform rule, not a spec
rule -- kept because portability to Claude Code is why the format was adopted),
and no XML tags in `name` or `description` (also a platform rule).

The frontmatter is parsed by `app.agent.skills.parse_frontmatter`, the same
parser the runtime uses, so the gate and the loader cannot disagree about what a
file says. That parser takes no YAML dependency, because the image does not have
one.

Usage:
    uv run python scripts/check_skills.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from check_ascii_source import offenders  # noqa: E402

from app.agent.skills import (  # noqa: E402
    ALWAYS,
    LOADING_KINDS,
    SkillFormatError,
    parse_frontmatter,
)
from app.agent.tools import RESULT_FIELDS, TOOL_NAMES  # noqa: E402

SKILLS_DIR = REPO_ROOT / "app" / "agent" / "skills"

# One group per hyphen-separated run: this is the spec's three name rules
# (no leading hyphen, no trailing hyphen, no `--`) written once.
NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
XML_TAG_RE = re.compile(r"<[a-zA-Z/][^>]*>")
RESERVED_WORDS = ("anthropic", "claude")

BODY_TOKEN_LIMIT = 5000
ALWAYS_TOKEN_LIMIT = 300
DESCRIPTION_LIMIT = 1024
NAME_LIMIT = 64

# Backticked lowercase identifiers that are neither a tool nor a result field and
# are still legitimate: they name something in the codebase a skill is entitled to
# talk about. Every entry is a hole in the tool-contract coupling, so the list is
# meant to stay short and each entry carries its reason.
# Empty on purpose, and worth keeping as an empty set rather than deleting: it is the
# place an exception goes when one is genuinely needed, and the fact that neither
# shipped skill needs one is the evidence that a skill can be written entirely in
# contract names. Two entries were added here speculatively while writing this gate
# and removed for the reason this project refuses speculative abstraction anywhere
# else -- an allowance admitted for a hypothetical skill is a hole in the coupling
# with nothing on the other side of it.
ALLOWED_PROSE: frozenset[str] = frozenset()

IDENTIFIER_RE = re.compile(r"`([a-z][a-z0-9_]{2,})`")


def estimate_tokens(text: str) -> int:
    """Approximate token count; no tokenizer is available here.

    ASCII runs about 4 chars per token, CJK about 1. The estimate leans high
    on purpose -- this gate should rather false-positive than let an oversized
    skill through. Swap in a real tokenizer once the model SDK is wired up.
    """
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    wide_chars = len(text) - ascii_chars
    return ascii_chars // 4 + wide_chars


def check_one(skill_md: Path, errs: list[str]) -> tuple[str | None, int]:
    """Check one skill. Returns (loading, body tokens) for the whole-set rules."""
    try:
        rel = skill_md.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        # A path outside the repo, which happens for exactly one caller: the
        # adversarial tests, which build a broken skill in a tmp directory. Every
        # rule below is worth more when a test can watch it fire.
        rel = skill_md.as_posix()
    skill_dir = skill_md.parent

    if (skill_dir / "scripts").is_dir():
        errs.append(
            f"{rel}: skill has a scripts/ directory; that bypasses the tool layer "
            "and numeric_verify"
        )

    bad = offenders(skill_md)
    if bad:
        line, col, char = bad[0]
        errs.append(f"{rel}:{line}:{col}: non-ASCII character {char!r}; skills are English")

    try:
        meta, body = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    except SkillFormatError as exc:
        errs.append(f"{rel}: {exc}")
        return None, 0

    name = meta.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name) or len(name) > NAME_LIMIT:
        errs.append(
            f"{rel}: name must be 1-{NAME_LIMIT} chars of [a-z0-9-], no leading, "
            f"trailing or doubled hyphen, got {name!r}"
        )
    else:
        if not re.search(r"[a-z]", name):
            errs.append(f"{rel}: name has no letter in it: {name!r}")
        if any(w in name for w in RESERVED_WORDS):
            errs.append(f"{rel}: name contains a reserved word (anthropic/claude): {name!r}")
        if name != skill_dir.name:
            errs.append(f"{rel}: name {name!r} does not match its directory {skill_dir.name!r}")
        if XML_TAG_RE.search(name):
            errs.append(f"{rel}: name contains an XML tag")

    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errs.append(f"{rel}: description must not be empty")
    elif len(desc) > DESCRIPTION_LIMIT:
        errs.append(f"{rel}: description is {len(desc)} chars, limit {DESCRIPTION_LIMIT}")
    elif XML_TAG_RE.search(desc):
        errs.append(f"{rel}: description contains an XML tag")

    extra = meta.get("metadata")
    loading = extra.get("loading") if isinstance(extra, dict) else None
    if loading not in LOADING_KINDS:
        errs.append(
            f"{rel}: metadata.loading must be one of {'|'.join(LOADING_KINDS)}, got {loading!r}"
        )

    tokens = estimate_tokens(body)
    if tokens >= BODY_TOKEN_LIMIT:
        errs.append(f"{rel}: body is roughly {tokens} tokens, limit {BODY_TOKEN_LIMIT}")
    if loading == ALWAYS and tokens >= ALWAYS_TOKEN_LIMIT:
        errs.append(
            f"{rel}: metadata.loading=always but the body is roughly {tokens} tokens, "
            f"limit {ALWAYS_TOKEN_LIMIT}. always-loaded skills sit in the prefix, so "
            "they must be short"
        )

    # The drift check the design asks for, and the whole reason it is worth having:
    # a skill naming a renamed tool sends the model to call something that is not
    # there, and the model follows the skill rather than the registry. Tool and
    # field get separate messages because they are separate fixes -- one renames a
    # tool, the other renames or exposes a field.
    for mentioned in sorted(set(IDENTIFIER_RE.findall(body))):
        if mentioned in TOOL_NAMES or mentioned in RESULT_FIELDS or mentioned in ALLOWED_PROSE:
            continue
        if mentioned.startswith("get_") or mentioned.endswith("_tool"):
            errs.append(f"{rel}: mentions tool `{mentioned}`, not in the current toolset")
        else:
            errs.append(
                f"{rel}: mentions `{mentioned}`, which is neither a tool nor a field of "
                "any typed tool result"
            )
    return loading, tokens


def main() -> int:
    if not SKILLS_DIR.is_dir():
        # No longer a legal state: the skills ship inside `app/`, which is what
        # puts them in the image, and they are tracked. An absent directory is a
        # broken checkout or a moved package, not "before Block 05".
        print(f"FAIL check_skills: no skills directory at {SKILLS_DIR}")
        return 1

    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    if not skill_files:
        print(f"FAIL check_skills: {SKILLS_DIR} exists but contains no */SKILL.md")
        return 1

    errs: list[str] = []
    always_total = 0
    for f in skill_files:
        loading, tokens = check_one(f, errs)
        if loading == ALWAYS:
            always_total += tokens

    if always_total >= ALWAYS_TOKEN_LIMIT:
        errs.append(
            f"the always-loaded skills total roughly {always_total} tokens, limit "
            f"{ALWAYS_TOKEN_LIMIT}. They all sit in the cached prefix together, so the "
            "sum is what a thread pays"
        )

    if errs:
        print(f"FAIL check_skills: {len(errs)} problem(s)")
        for e in errs:
            print(f"  {e}")
        return 1

    print(
        f"OK check_skills: {len(skill_files)} skill(s), {always_total} always-loaded token(s), "
        f"{len(TOOL_NAMES)} tool name(s) and {len(RESULT_FIELDS)} field name(s) in the vocabulary"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
