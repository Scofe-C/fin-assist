"""门禁：skill 格式契约。

条款逐条来自 docs/blocks/05-skills.md:231-238 与 CLAUDE.md Do Not：
  - frontmatter 可解析
  - name ≤ 64 字符、仅小写字母/数字/连字符、无 XML 标签、不含保留词 anthropic/claude
  - description 非空、≤ 1024 字符、无 XML 标签
  - SKILL.md 本体 < 5000 token；x-loading: always 类 < 300 token
  - x-loading ∈ {always, on_demand}
  - skill 目录不得有 scripts/（会绕过 tool 层与 numeric_verify）
  - skill 中提及的每个工具名必须存在于当前 toolset

skills/ 目录在 Block 05 之前不存在，那是合法状态，此时正常退出 0。
toolset 注册表在 Block 03 之前不存在，此时跳过工具名检查并显式说明跳过了。

用法：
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
    """[Assumption] 没有可用的 tokenizer，用字符数近似。

    ASCII 约 4 字符/token，CJK 约 1 字符/token。这是保守方向的估计
    （倾向于高估），门禁宁可误报也不放过超长 skill。
    真接上模型 SDK 后应换成真 tokenizer。
    """
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    wide_chars = len(text) - ascii_chars
    return ascii_chars // 4 + wide_chars


def load_toolset_names() -> set[str] | None:
    """返回当前 toolset 的工具名集合；注册表尚不存在时返回 None。"""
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
            f"{rel}: skill 目录含 scripts/。skill 自带脚本会绕过 tool 层与 numeric_verify"
        )

    parsed = split_frontmatter(skill_md.read_text(encoding="utf-8"))
    if parsed is None:
        errs.append(f"{rel}: frontmatter 缺失或无法解析")
        return
    meta, body = parsed

    name = meta.get("name")
    if not isinstance(name, str) or not NAME_RE.match(name):
        errs.append(f"{rel}: name 必须是 ≤64 字符的小写字母/数字/连字符，实际 {name!r}")
    elif any(w in name for w in RESERVED_WORDS):
        errs.append(f"{rel}: name 含保留词（anthropic/claude）：{name!r}")

    desc = meta.get("description")
    if not isinstance(desc, str) or not desc.strip():
        errs.append(f"{rel}: description 不得为空")
    elif len(desc) > 1024:
        errs.append(f"{rel}: description {len(desc)} 字符，超过 1024")
    elif XML_TAG_RE.search(desc):
        errs.append(f"{rel}: description 含 XML 标签")

    if isinstance(name, str) and XML_TAG_RE.search(name):
        errs.append(f"{rel}: name 含 XML 标签")

    loading = meta.get("x-loading")
    if loading not in VALID_LOADING:
        errs.append(f"{rel}: x-loading 必须是 always | on_demand，实际 {loading!r}")

    tokens = estimate_tokens(body)
    if tokens >= BODY_TOKEN_LIMIT:
        errs.append(f"{rel}: 本体约 {tokens} token，超过 {BODY_TOKEN_LIMIT}")
    if loading == "always" and tokens >= ALWAYS_TOKEN_LIMIT:
        errs.append(
            f"{rel}: x-loading=always 但本体约 {tokens} token，超过 {ALWAYS_TOKEN_LIMIT}。"
            " always 类常驻前缀，必须短"
        )

    if toolset is not None:
        for mentioned in set(re.findall(r"`([a-z][a-z0-9_]{2,})`", body)):
            if mentioned.endswith("_tool") or mentioned in toolset:
                continue
            if re.fullmatch(r"[a-z]+_[a-z_]+", mentioned) and mentioned not in toolset:
                errs.append(f"{rel}: 提及的工具名 `{mentioned}` 不在当前 toolset 中")


def main() -> int:
    if not SKILLS_DIR.is_dir():
        print("OK check_skills: skills/ 尚不存在（Block 05 之前的合法状态），跳过")
        return 0

    skill_files = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    if not skill_files:
        print(f"FAIL check_skills: {SKILLS_DIR.name}/ 存在但没有任何 */SKILL.md")
        return 1

    toolset = load_toolset_names()
    errs: list[str] = []
    for f in skill_files:
        check_one(f, toolset, errs)

    if errs:
        print(f"FAIL check_skills: {len(errs)} 处违规\n")
        for e in errs:
            print(f"  {e}")
        return 1

    note = "" if toolset is not None else "（toolset 注册表尚不存在，已跳过工具名检查）"
    print(f"OK check_skills: {len(skill_files)} 个 skill 全部合规 {note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
