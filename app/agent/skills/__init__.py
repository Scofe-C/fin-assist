"""The skills layer: metadata into the prefix, one body on request.

Block 05 adopts the Agent Skills file format and implements the loading itself,
because this project runs its own harness. Three tiers were designed and two are
here:

    tier 1   name + description of every `on_demand` skill, rendered into system
             segment [3]; the full body of every `always` skill into segment [2]
    tier 2   `load_skill(name)`, one extra round trip, full body
    tier 3   `references/` -- deliberately not implemented, and the design says so

Five things about this module are decisions rather than mechanics.

**No YAML.** `pyyaml` is a dev-group dependency and the image builds with
`--no-dev`, so a loader importing it would work in every test and raise
`ModuleNotFoundError` in every container. The frontmatter parser here is
deliberately narrow -- flat `key: value` lines plus one nesting level under
`metadata:` -- and refuses anything else loudly. That is affordable only because
this project installs no third-party skills, which is a settled decision rather
than a temporary state.

**`metadata: {loading: ...}` rather than a top-level `x-loading`.** The design
settled on `x-loading` from second-hand summaries of the format. The
specification, read directly in Unit 31, defines `metadata` as "a map from string
keys to string values" for exactly this purpose and enumerates the top-level
fields it does define. A compliant runtime ignores keys it does not recognise, so
`x-loading` would not have broken anything -- but a strict validator would reject
it, and the reason for adopting the format at all is portability.

**A missing directory is an error, not an empty index.** `SkillsUnavailable` is
raised rather than returning nothing, because the failure it guards against is a
packaging miss: the skills live under `app/` so the Dockerfile's `COPY app/`
carries them, and a repo-root `skills/` would have been absent from the image
with no symptom other than a model that had forgotten how to work.

**The index is sorted and each description is one line.** Segments [2] and [3]
sit inside the cached prefix, ahead of the breakpoint. Iterating a directory in
filesystem order would change the prefix between two processes that read the same
skills, which is a cache miss with nothing in the diff to explain it -- the same
argument that already sorts tool definitions.

**The version hashes content, not bytes.** Line endings are normalised before
hashing: a CRLF checkout on Windows and an LF one on CI would otherwise disagree
about which skillset a run used, and section 7's premise is that
`agent_run.skillset_version` can be compared across twelve months of history.
The relative path is in the stream too, so renaming a skill moves the version
even when no character of its text changed.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Final

SKILLS_ROOT: Final[Path] = Path(__file__).resolve().parent
VERSION_FILE: Final[str] = "VERSION"

ALWAYS: Final[str] = "always"
ON_DEMAND: Final[str] = "on_demand"
LOADING_KINDS: Final[tuple[str, ...]] = (ALWAYS, ON_DEMAND)

_QUOTES: Final[str] = "\"'"


class SkillsUnavailable(RuntimeError):
    """No skills directory, or one with nothing in it."""


class SkillFormatError(ValueError):
    """A SKILL.md this loader will not read. The gate says the same thing earlier."""


@dataclass(frozen=True, slots=True)
class SkillMeta:
    name: str
    description: str
    loading: str
    body: str
    relpath: str


@dataclass(frozen=True, slots=True)
class Catalogue:
    """What one process holds: the prefix segments, the bodies, and the version."""

    always: tuple[str, ...]
    index: tuple[str, ...]
    version: str
    bodies: Mapping[str, str]

    def on_demand_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.bodies))

    def body_of(self, name: str) -> str | None:
        """The body a `load_skill` call gets, or None -- including for an `always`
        skill, which is already in the prefix and is not offered for invocation."""
        return self.bodies.get(name)


def parse_frontmatter(text: str) -> tuple[dict[str, object], str]:
    """The narrow parser. Returns (frontmatter, body), or raises."""
    if not text.startswith("---"):
        raise SkillFormatError("no frontmatter: the file must open with ---")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise SkillFormatError("frontmatter is not closed by a second ---")
    meta: dict[str, object] = {}
    nested: dict[str, str] | None = None
    for raw in parts[1].splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indented = line[:1].isspace()
        stripped = line.strip()
        if ":" not in stripped:
            raise SkillFormatError(f"not a key: value line: {raw!r}")
        key, _, value = stripped.partition(":")
        key, value = key.strip(), value.strip()
        if indented:
            if nested is None:
                raise SkillFormatError(f"indented line with no mapping above it: {raw!r}")
            nested[key] = _unquote(value)
            continue
        if not value:
            nested = {}
            meta[key] = nested
            continue
        nested = None
        meta[key] = _unquote(value)
    return meta, parts[2]


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in _QUOTES:
        return value[1:-1]
    return value


def read_skill(skill_md: Path, root: Path) -> SkillMeta:
    meta, body = parse_frontmatter(skill_md.read_text(encoding="utf-8"))
    name = meta.get("name")
    description = meta.get("description")
    extra = meta.get("metadata")
    loading = extra.get("loading") if isinstance(extra, dict) else None
    if not isinstance(name, str) or not name:
        raise SkillFormatError(f"{skill_md}: name is missing")
    if not isinstance(description, str) or not description:
        raise SkillFormatError(f"{skill_md}: description is missing")
    if loading not in LOADING_KINDS:
        raise SkillFormatError(
            f"{skill_md}: metadata.loading must be one of {LOADING_KINDS}, got {loading!r}"
        )
    return SkillMeta(
        name=name,
        description=" ".join(description.split()),
        loading=loading,
        body=body.strip("\n"),
        relpath=skill_md.relative_to(root).as_posix(),
    )


def skill_files(root: Path) -> list[Path]:
    return sorted(root.glob("*/SKILL.md"), key=lambda p: p.relative_to(root).as_posix())


def compute_version(metas: list[SkillMeta], root: Path) -> str:
    """`VERSION` plus a content hash, and the two move independently on purpose:
    a hand bump says the meaning changed, the hash says any byte did."""
    declared = root / VERSION_FILE
    base = declared.read_text(encoding="utf-8").strip() if declared.is_file() else "0"
    digest = hashlib.sha256()
    for meta in sorted(metas, key=lambda m: m.relpath):
        text = (root / meta.relpath).read_text(encoding="utf-8").replace("\r\n", "\n")
        digest.update(meta.relpath.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(text.encode("utf-8"))
        digest.update(b"\x00")
    return f"{base}+{digest.hexdigest()[:8]}"


def load(root: Path | None = None) -> Catalogue:
    root = root or SKILLS_ROOT
    if not root.is_dir():
        raise SkillsUnavailable(f"no skills directory at {root}")
    files = skill_files(root)
    if not files:
        raise SkillsUnavailable(f"{root} contains no */SKILL.md")
    metas = [read_skill(f, root) for f in files]
    seen: set[str] = set()
    for meta in metas:
        if meta.name in seen:
            raise SkillFormatError(f"two skills named {meta.name!r}")
        seen.add(meta.name)
    ordered = sorted(metas, key=lambda m: m.name)
    return Catalogue(
        always=tuple(m.body for m in ordered if m.loading == ALWAYS),
        index=tuple(f"- {m.name}: {m.description}" for m in ordered if m.loading == ON_DEMAND),
        version=compute_version(metas, root),
        bodies={m.name: m.body for m in ordered if m.loading == ON_DEMAND},
    )


@lru_cache(maxsize=1)
def catalogue() -> Catalogue:
    """The process-wide catalogue. Skills are files in the image; they do not
    change under a running process, and re-reading them per turn would put a
    filesystem read on the path of every request."""
    return load()


def reload() -> None:
    catalogue.cache_clear()
