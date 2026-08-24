"""Block 05: the loader, the tool, and the gate watching both.

Three groups, and the middle one is the reason this file is long. The loader is
mechanical. The gate's rules are each a defence, and ARCHITECTURE.md section 8
says a defence with no test guarding it does not exist -- the `scripts/` rule has
been written in that gate since before Block 05 and had never once been watched
fire, because there were no skills to fire it on.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from check_skills import (  # noqa: E402
    ALWAYS_TOKEN_LIMIT,
    check_one,
    estimate_tokens,
)

from app.agent import skills  # noqa: E402
from app.agent.context import ThreadContext, build_context  # noqa: E402
from app.agent.results import MemoryTurnStore  # noqa: E402
from app.agent.tools import RESULT_FIELDS, TOOL_NAMES  # noqa: E402
from app.agent.tools.impl import default_registry, load_skill_tool  # noqa: E402
from app.domain.numeric_verify import ToolReceipt, harvest, verify  # noqa: E402

SKILL = """---
name: {name}
description: {description}
metadata:
  loading: {loading}
---

{body}
"""


def write_skill(
    root: Path,
    name: str,
    *,
    directory: str | None = None,
    description: str = "What it does, and when to use it.",
    loading: str = "on_demand",
    body: str = "Some method.",
) -> Path:
    skill_dir = root / (directory or name)
    skill_dir.mkdir(parents=True)
    path = skill_dir / "SKILL.md"
    path.write_text(
        SKILL.format(name=name, description=description, loading=loading, body=body),
        encoding="utf-8",
    )
    return path


# -- the loader ----------------------------------------------------------------


def test_frontmatter_parses_a_nested_mapping():
    meta, body = skills.parse_frontmatter(
        "---\nname: a-b\ndescription: d\nmetadata:\n  loading: always\n---\nbody text\n"
    )
    assert meta == {"name": "a-b", "description": "d", "metadata": {"loading": "always"}}
    assert body.strip() == "body text"


@pytest.mark.parametrize(
    "text",
    [
        "no frontmatter here",
        "---\nname: a\n",
        "---\nname a\n---\nbody",
        "---\n  loading: always\n---\nbody",
    ],
)
def test_frontmatter_refuses_rather_than_guesses(text: str):
    with pytest.raises(skills.SkillFormatError):
        skills.parse_frontmatter(text)


def test_an_always_skill_is_a_body_and_not_an_index_entry(tmp_path: Path):
    """The design's whole reason for the two classes. An `always` skill is in the
    prefix already, so listing it for invocation would buy a round trip to fetch
    something the model can already read."""
    write_skill(tmp_path, "b-always", loading="always", body="Always text.")
    write_skill(tmp_path, "a-demand", loading="on_demand", body="On demand text.")
    cat = skills.load(tmp_path)

    assert cat.always == ("Always text.",)
    assert cat.index == ("- a-demand: What it does, and when to use it.",)
    assert cat.on_demand_names() == ("a-demand",)
    assert cat.body_of("b-always") is None


def test_the_index_is_sorted_by_name_and_not_by_the_filesystem(tmp_path: Path):
    """Segments [2] and [3] are inside the cached prefix. Two processes reading the
    same skills in a different order would produce a different prefix, which is a
    cache miss with nothing in the diff -- the argument that already sorts tools."""
    for name in ("zulu-one", "alpha-two", "mike-three"):
        write_skill(tmp_path, name)
    assert skills.load(tmp_path).index == tuple(
        f"- {n}: What it does, and when to use it."
        for n in ("alpha-two", "mike-three", "zulu-one")
    )


def test_a_description_is_folded_to_one_line(tmp_path: Path):
    write_skill(tmp_path, "a-b", description="First   part\tand    second part.")
    assert skills.load(tmp_path).index == ("- a-b: First part and second part.",)


def test_the_version_ignores_line_endings_and_notices_a_rename(tmp_path: Path):
    """A CRLF checkout and an LF one must agree, or `agent_run.skillset_version`
    cannot be compared across the twelve months of history section 7 wants. A
    rename with no content change still has to move it."""
    lf = tmp_path / "lf"
    crlf = tmp_path / "crlf"
    lf.mkdir()
    crlf.mkdir()
    (lf / "VERSION").write_text("1\n", encoding="utf-8")
    (crlf / "VERSION").write_text("1\n", encoding="utf-8")
    path = write_skill(lf, "a-b", body="line one\nline two")
    text = path.read_text(encoding="utf-8")
    other = write_skill(crlf, "a-b", body="x")
    other.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))

    assert skills.load(lf).version == skills.load(crlf).version

    renamed = tmp_path / "renamed"
    renamed.mkdir()
    (renamed / "VERSION").write_text("1\n", encoding="utf-8")
    moved = write_skill(renamed, "a-c", body="x")
    moved.write_bytes(text.replace("name: a-b", "name: a-c").encode("utf-8"))
    assert skills.load(renamed).version != skills.load(lf).version


def test_the_declared_version_and_the_content_hash_move_independently(tmp_path: Path):
    write_skill(tmp_path, "a-b")
    (tmp_path / "VERSION").write_text("1\n", encoding="utf-8")
    first = skills.load(tmp_path).version
    (tmp_path / "VERSION").write_text("2\n", encoding="utf-8")
    second = skills.load(tmp_path).version
    assert first.split("+")[1] == second.split("+")[1]
    assert first.split("+")[0] != second.split("+")[0]


def test_a_missing_or_empty_root_is_an_error_and_not_an_empty_catalogue(tmp_path: Path):
    """The failure this guards is a packaging miss. A repo-root `skills/` would
    have been absent from the image -- the Dockerfile copies `app/` -- and the only
    symptom would have been a model that had forgotten how to work."""
    with pytest.raises(skills.SkillsUnavailable):
        skills.load(tmp_path / "nope")
    with pytest.raises(skills.SkillsUnavailable):
        skills.load(tmp_path)


def test_two_skills_of_one_name_is_refused(tmp_path: Path):
    write_skill(tmp_path, "a-b", directory="one")
    write_skill(tmp_path, "a-b", directory="two")
    with pytest.raises(skills.SkillFormatError):
        skills.load(tmp_path)


# -- the tool ------------------------------------------------------------------


async def test_load_skill_returns_one_string_and_no_envelope():
    """`body` must stay a single string. `harvest` walks a result for leaves it can
    read as numbers; a markdown document is not one, so a skill contributes nothing
    to the whitelist. Split it into lines or sections and every example figure in a
    SKILL.md becomes a value the model may cite as if a tool had returned it."""
    cat = skills.catalogue()
    spec = load_skill_tool(cat)
    result = await spec.handler({"name": cat.on_demand_names()[0]})

    assert set(result) == {"name", "body"}
    assert isinstance(result["body"], str)
    assert "as_of" not in result and "data_quality" not in result
    assert harvest([ToolReceipt(seq=1, name="load_skill", result=result)]) == {}


async def test_a_figure_quoted_out_of_a_skill_does_not_verify():
    """The other direction of the same rule, asserted rather than reasoned about."""
    cat = skills.catalogue()
    name = cat.on_demand_names()[0]
    result = await load_skill_tool(cat).handler({"name": name})
    transcript = [ToolReceipt(seq=1, name="load_skill", result=result)]

    outcome = verify("The portfolio is 42.5%[t1:body] concentrated.", transcript)
    assert not outcome.passed, "a number attributed to a skill body must not pass"


async def test_an_unknown_name_answers_with_the_list():
    from app.agent.tools.registry import ToolError

    cat = skills.catalogue()
    with pytest.raises(ToolError) as exc:
        await load_skill_tool(cat).handler({"name": "no-such-skill"})
    for name in cat.on_demand_names():
        assert name in str(exc.value)


def test_the_tool_vocabulary_matches_the_registry_it_mirrors():
    """`TOOL_NAMES` is written out because a gate must not need a database to know
    what the tools are called. This is what keeps the copy honest."""
    registry = default_registry(None, None, 1, MemoryTurnStore())  # type: ignore[arg-type]
    assert set(TOOL_NAMES) == set(registry.names)
    assert "load_skill" in TOOL_NAMES


def test_the_field_vocabulary_is_the_wire_and_not_the_domain():
    """`fallback_from` exists on `risk_model.VolEstimate` and never reaches a tool
    result, so a skill naming it would send the model looking for a field that is
    not there. That asymmetry is the reason this set is derived from the TypedDicts
    rather than from the dataclasses."""
    assert "converged" in RESULT_FIELDS
    assert "fallback_from" not in RESULT_FIELDS
    assert "hhi" in RESULT_FIELDS, "a metric name travels as a value and is still a contract"


# -- the prefix ----------------------------------------------------------------


def test_the_skill_segments_do_not_move_the_prefix_between_two_loads():
    cat_a = skills.load()
    cat_b = skills.load()

    def prompt(cat: skills.Catalogue):
        return build_context(
            ThreadContext(
                system_prompt="core",
                prompt_version="chat@3",
                toolset_version="7",
                tool_definitions=[],
                environment=_environment(),
                always_skills=cat.always,
                skill_index=cat.index,
                skillset_version=cat.version,
                user_message="hello",
            )
        )

    assert prompt(cat_a).prefix_fingerprint() == prompt(cat_b).prefix_fingerprint()


def _environment():
    from datetime import UTC, datetime

    from app.agent.context import EnvironmentContext

    return EnvironmentContext(
        now=datetime(2026, 8, 24, 12, 0, tzinfo=UTC),
        base_currency="USD",
        timezone="America/New_York",
    )


# -- the shipped skills --------------------------------------------------------


def test_no_shipped_skill_restates_the_annotation_grammar():
    """The grammar is in the system prompt, built from `CALC_OPERATORS` so it cannot
    drift from the evaluator. A skill restating it would be a second copy that can
    -- and section 4 of the design is explicit that an unnecessary instruction is a
    conflict the model has to adjudicate before it starts work."""
    from app.domain.numeric_verify import CALC_OPERATORS

    cat = skills.load()
    for text in (*cat.always, *cat.bodies.values()):
        assert "[calc:" not in text and "[t1:" not in text and "[est]" not in text
        # Three or more on one line, not one word anywhere: `sum`, `min` and `max`
        # are ordinary English, and a rule that refused them would refuse a sentence
        # about the sum of squared weights. What this catches is the shape of the
        # list itself, which is the thing that could drift from the evaluator.
        for line in text.splitlines():
            words = set(line.replace("`", " ").replace(",", " ").split())
            assert len(words & set(CALC_OPERATORS)) < 3, (
                f"a skill must not restate the calc operator list: {line!r}"
            )


def test_the_always_skills_fit_the_prefix_budget():
    cat = skills.load()
    total = sum(estimate_tokens(body) for body in cat.always)
    assert total < ALWAYS_TOKEN_LIMIT


# -- the gate, watched firing --------------------------------------------------


def test_the_scripts_rule_fires(tmp_path: Path):
    """The oldest rule in that gate and the first time anything has watched it
    work. A skill shipping its own script would compute a number outside the tool
    layer, which is the one thing `numeric_verify` cannot see past."""
    path = write_skill(tmp_path, "a-b")
    (path.parent / "scripts").mkdir()
    errs: list[str] = []
    check_one(path, errs)
    assert any("scripts/" in e for e in errs)


@pytest.mark.parametrize(
    "name,directory",
    [
        ("-leading", None),
        ("trailing-", None),
        ("double--hyphen", None),
        ("Upper", None),
        ("123", None),
        ("a-b", "different-directory"),
    ],
)
def test_the_name_rules_fire(tmp_path: Path, name: str, directory: str | None):
    errs: list[str] = []
    check_one(write_skill(tmp_path, name, directory=directory), errs)
    assert errs, f"{name!r} in {directory or name!r} should have been refused"


def test_a_tool_that_does_not_exist_fires(tmp_path: Path):
    errs: list[str] = []
    check_one(write_skill(tmp_path, "a-b", body="Call `get_news` first."), errs)
    assert any("get_news" in e and "toolset" in e for e in errs)


def test_a_field_that_does_not_reach_the_wire_fires(tmp_path: Path):
    errs: list[str] = []
    check_one(write_skill(tmp_path, "a-b", body="Read `fallback_from`."), errs)
    assert any("fallback_from" in e and "field" in e for e in errs)


def test_a_non_ascii_skill_fires(tmp_path: Path):
    path = write_skill(tmp_path, "a-b")
    # Built from a codepoint rather than typed: `tests/` is scanned by the ASCII
    # gate, so a literal CJK character here would fail the gate this test is about.
    yuan = chr(0x5143)
    path.write_text(path.read_text(encoding="utf-8") + "price rose 3 " + yuan, encoding="utf-8")
    errs: list[str] = []
    check_one(path, errs)
    assert any("non-ASCII" in e for e in errs)


def test_an_oversized_always_skill_fires(tmp_path: Path):
    errs: list[str] = []
    check_one(write_skill(tmp_path, "a-b", loading="always", body="word " * 400), errs)
    assert any("always" in e for e in errs)


def test_an_unknown_loading_value_fires(tmp_path: Path):
    errs: list[str] = []
    check_one(write_skill(tmp_path, "a-b", loading="sometimes"), errs)
    assert any("loading" in e for e in errs)


def test_a_description_over_the_limit_fires(tmp_path: Path):
    errs: list[str] = []
    check_one(write_skill(tmp_path, "a-b", description="d" * 1025), errs)
    assert any("description" in e for e in errs)
