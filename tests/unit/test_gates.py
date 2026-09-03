"""Tests for the gates themselves.

Adding a defence means adding a test for it -- a defence nothing tests is not a
defence. What these guard is that the gates actually catch violations, and that
they are not tripped by comments and string literals.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from check_all import PASS, SKIP, decide_skills_gate  # noqa: E402
from check_ascii_source import offenders  # noqa: E402
from check_doc_links import anchors, slugify  # noqa: E402
from check_no_float_money import FloatFinder  # noqa: E402
from check_skills import estimate_tokens  # noqa: E402

from app.agent.results import MemoryTurnStore  # noqa: E402
from app.agent.tools.impl import default_registry  # noqa: E402


def hits(source: str) -> list[str]:
    finder = FloatFinder()
    finder.visit(ast.parse(source))
    return [why for _, _, why in finder.hits]


# -- check_no_float_money -----------------------------------------------------


def test_catches_float_call():
    assert hits("x = float('1.5')") == ["float() call"]


def test_catches_float_annotations_everywhere():
    src = (
        "def f(a: float, *, b: float = 0, **kw: float) -> float:\n    c: float = 0\n    return c\n"
    )
    assert len(hits(src)) == 5


def test_catches_float_nested_in_container_annotation():
    assert hits("def f() -> list[float]: ...")
    assert hits("def f(x: dict[str, float]) -> None: ...")


def test_ignores_float_in_comments_and_strings():
    """This case is the entire reason the gate uses the AST and not grep."""
    src = "# float( is banned here\nMSG = 'do not use float( for money'\n"
    assert hits(src) == []


def test_ignores_decimal_usage():
    src = "from decimal import Decimal\nx = Decimal(repr(1.5))\n"
    assert hits(src) == []


def test_gate_script_itself_would_pass():
    """The gate script mentions float a dozen times; a grep version would fail
    on its own source."""
    source = (REPO_ROOT / "scripts" / "check_no_float_money.py").read_text(encoding="utf-8")
    assert "float(" in source, "precondition: the text really does contain float("
    assert hits(source) == []


# -- check_frontend_money -----------------------------------------------------
#
# The sibling of the gate above, and the opposite trade: it reads text rather
# than an AST, so it does see comments -- which is the point, since a literal in
# a docstring is how the rule gets restated and then followed. That makes the
# word boundary on `Number` load-bearing in both directions, and both directions
# are asserted here. This file is not under frontend/ and so is not scanned by
# it, so the cases can be written as plain literals.


def run_frontend_money(root: Path, monkeypatch) -> int:
    import check_frontend_money

    monkeypatch.setattr(check_frontend_money, "FRONTEND", root)
    return check_frontend_money.main()


@pytest.mark.parametrize(
    "line",
    [
        'const a = Number("1");',
        "const b = parseFloat(raw);",
        "const c = new Decimal(s).toNumber();",
    ],
)
def test_frontend_money_catches_every_way_into_a_float(line: str):
    from check_frontend_money import BANNED

    assert BANNED.search(line) is not None


@pytest.mark.parametrize("line", ["asNumber(pref)", "wholeNumber(cookieValue)", "d.toNumberish(x)"])
def test_frontend_money_is_about_the_global_and_not_the_substring(line: str):
    """Without the word boundary these were six false hits and the gate stayed red."""
    from check_frontend_money import BANNED

    assert BANNED.search(line) is None


def test_frontend_money_gate_fails_on_a_real_parse(tmp_path: Path, monkeypatch, capsys):
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "widget.ts").write_text('export const w = Number("1");\n', encoding="utf-8")
    assert run_frontend_money(tmp_path, monkeypatch) == 1
    assert "lib/widget.ts:1" in capsys.readouterr().out


def test_frontend_money_gate_passes_the_two_allowed_files(tmp_path: Path, monkeypatch):
    """`money.ts` is the one module allowed one; `eslint.config.mjs` names the rule."""
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "money.ts").write_text("export const n = Number(s);\n", encoding="utf-8")
    (tmp_path / "eslint.config.mjs").write_text("// no Number( here\n", encoding="utf-8")
    (tmp_path / "lib" / "ok.ts").write_text("export const v = asNumber(p);\n", encoding="utf-8")
    assert run_frontend_money(tmp_path, monkeypatch) == 0


def test_frontend_money_gate_skips_generated_directories(tmp_path: Path, monkeypatch):
    """A build output is not source, and `.next` holds compiled copies of every page.

    The real source beside them is load-bearing: with only pruned directories the scan
    is empty, and the pass would be the vacuous one the test below refuses.
    """
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "ok.ts").write_text("export const v = asNumber(p);\n", encoding="utf-8")
    for skipped in ("node_modules", ".next"):
        (tmp_path / skipped).mkdir()
        (tmp_path / skipped / "x.ts").write_text("parseFloat(s)\n", encoding="utf-8")
    assert run_frontend_money(tmp_path, monkeypatch) == 0


def test_frontend_money_gate_fails_rather_than_passing_over_nothing(tmp_path: Path, monkeypatch):
    """A gate pointed at nothing reports a pass otherwise, and there are two ways there.

    An absent directory is the loud one. An empty scan is the quiet one and fails open:
    a suffix set or a prune rule that stops matching leaves every real parse unread.
    """
    assert run_frontend_money(tmp_path / "gone", monkeypatch) == 1
    (tmp_path / ".next").mkdir()
    (tmp_path / ".next" / "x.ts").write_text("parseFloat(s)\n", encoding="utf-8")
    assert run_frontend_money(tmp_path, monkeypatch) == 1


# -- check_ascii_source -------------------------------------------------------
#
# These need non-ASCII input, and this file is itself scanned by the gate --
# so the characters are written as \u escapes. The source stays ASCII while the
# runtime value is a real CJK character. Adding an allowlist entry instead would
# have punched a permanent hole in the gate to test the gate.

_CJK = chr(0x4E2D)  # a CJK ideograph, built by codepoint so this file stays ASCII


def test_ascii_gate_flags_non_ascii(tmp_path: Path):
    f = tmp_path / "sample.py"
    f.write_text(f'# this comment is ascii\nX = "{_CJK}"\n', encoding="utf-8")
    found = offenders(f)
    assert found, "the ASCII gate did not flag a non-ASCII character"
    assert found[0][0] == 2, "should report the line the character is on"


def test_ascii_gate_passes_plain_ascii(tmp_path: Path):
    f = tmp_path / "sample.py"
    f.write_text("# plain ascii only\nX = 1\n", encoding="utf-8")
    assert offenders(f) == []


def test_ascii_gate_flags_a_control_character(tmp_path: Path):
    """The corruption class, which is ASCII and so passed this gate for free.

    A backspace is invisible in a diff, in a terminal and in a review. Twice in one
    session a script writing documentation turned an intended `\\b` into U+0008 --
    Python's own escape for backspace -- and silently deleted the word the sentence
    was about. Nothing in the repo could see it: the character is under 128, so the
    language rule did not apply, and `ruff` does not read prose.
    """
    f = tmp_path / "sample.md"
    f.write_text("fine line\nthe pattern needs `\x08` here\n", encoding="utf-8")
    found = offenders(f)
    assert found, "the ASCII gate did not flag a control character"
    assert found[0][0] == 2
    assert "0008" in found[0][2], found


def test_ascii_gate_allows_a_tab(tmp_path: Path):
    """Under 32 but legitimate: `splitlines` keeps tabs and a Makefile needs them.
    Flagging every tab would make this gate fail on files it is right about."""
    f = tmp_path / "sample.py"
    f.write_text("X = 1\n\tY = 2\n", encoding="utf-8")
    assert offenders(f) == []


def test_ascii_gate_reports_at_most_one_hit_per_line(tmp_path: Path):
    f = tmp_path / "sample.py"
    f.write_text(f'X = "{_CJK * 3}"\n', encoding="utf-8")
    assert len(offenders(f)) == 1


# -- check_doc_links ----------------------------------------------------------


def write_md(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def run_doc_links(root: Path, monkeypatch) -> int:
    import check_doc_links

    monkeypatch.setattr(check_doc_links, "REPO_ROOT", root)
    monkeypatch.setattr(check_doc_links, "tracked_markdown", lambda: sorted(root.glob("*.md")))
    # Index coverage is the other defence in this gate and has its own tests below.
    # Stubbed here so a failure in one of these is a link that did not resolve, and
    # so the empty-input test still runs over an empty directory.
    monkeypatch.setattr(check_doc_links, "index_coverage", lambda: 0)
    return check_doc_links.main()


def run_index_coverage(root: Path, monkeypatch, index: str, indexed: str) -> int:
    import check_doc_links

    write_md(root, "index.md", index)
    write_md(root, "indexed.md", indexed)
    monkeypatch.setattr(check_doc_links, "REPO_ROOT", root)
    monkeypatch.setattr(check_doc_links, "INDEX", "index.md")
    monkeypatch.setattr(check_doc_links, "INDEXED", "indexed.md")
    return check_doc_links.index_coverage()


def index_with(*anchors: str, heading: str = "## 8. Cross-block dependencies") -> str:
    rows = "\n".join(f"| A change | A symbol | [why](indexed.md#{a}) |" for a in anchors)
    return f"{heading}\n\n| Change | Also check | Why |\n|---|---|---|\n{rows}\n\n## 9. Glossary\n"


def test_a_dot_in_a_heading_is_dropped_and_not_hyphenated():
    # The defect this gate found on its own first run, kept as the regression it is.
    # ARCHITECTURE.md linked to `#anything-a-process-does-before-_runloop-run` while
    # the heading produces `..._runlooprun`, and that link had already shipped.
    assert (
        slugify("Anything a process does before `_runloop.run`")
        == "anything-a-process-does-before-_runlooprun"
    )


def test_an_underscore_survives_and_markup_does_not():
    # Two opposite rules that one "strip the punctuation" pass would collapse:
    # `_` is part of the slug, and `**` and backticks are not part of the text.
    assert slugify("`numeric_verify` rules") == "numeric_verify-rules"
    assert slugify("**A second writer** on `alert_state`") == "a-second-writer-on-alert_state"


def test_repeated_headings_are_reachable_by_suffix(tmp_path: Path):
    # docs/technical/units.md has forty-five sections and most of them contain a `### Done`.
    path = write_md(tmp_path, "u.md", "### Done\n\ntext\n\n### Done\n\ntext\n")
    assert anchors(path) == {"done", "done-1"}


def test_a_hash_inside_a_fence_is_not_a_heading(tmp_path: Path):
    path = write_md(tmp_path, "f.md", "# Real\n\n```\n# Not a heading\n```\n")
    assert anchors(path) == {"real"}


def test_the_gate_catches_a_dead_anchor(tmp_path: Path, monkeypatch, capsys):
    write_md(tmp_path, "target.md", "## A section\n")
    write_md(tmp_path, "index.md", "See [it](target.md#a-sectionn).\n")
    assert run_doc_links(tmp_path, monkeypatch) == 1
    assert "a-sectionn" in capsys.readouterr().out


def test_the_gate_passes_a_live_anchor(tmp_path: Path, monkeypatch):
    write_md(tmp_path, "target.md", "## A section\n")
    write_md(tmp_path, "index.md", "See [it](target.md#a-section).\n")
    assert run_doc_links(tmp_path, monkeypatch) == 0


def test_the_gate_catches_a_missing_file(tmp_path: Path, monkeypatch, capsys):
    write_md(tmp_path, "index.md", "See [it](gone.md#x).\n")
    assert run_doc_links(tmp_path, monkeypatch) == 1
    assert "does not exist" in capsys.readouterr().out


def test_the_gate_fails_rather_than_passing_over_nothing(tmp_path: Path, monkeypatch):
    # A check that ran over no files must not print OK. This project's oldest defect,
    # and the reason every gate here carries an empty-input branch.
    assert run_doc_links(tmp_path, monkeypatch) == 1


# -- check_doc_links: index coverage ------------------------------------------
#
# Resolution and coverage are two halves of one rename. Every test below is about
# the half that notices a row was left behind rather than moved.


def test_index_coverage_passes_when_every_section_has_its_row(tmp_path: Path, monkeypatch):
    assert (
        run_index_coverage(
            tmp_path,
            monkeypatch,
            index_with("first", "second"),
            "# Title\n\n## First\n\ntext\n\n## Second\n\ntext\n",
        )
        == 0
    )


def test_index_coverage_catches_a_section_no_row_reaches(tmp_path: Path, monkeypatch, capsys):
    # The failure shape: a heading was reworded, its own row was updated, and the
    # section that used to answer the other row is now unreachable prose.
    assert (
        run_index_coverage(
            tmp_path,
            monkeypatch,
            index_with("first"),
            "# Title\n\n## First\n\ntext\n\n## Second\n\ntext\n",
        )
        == 1
    )
    out = capsys.readouterr().out
    assert "'## Second' is reached by no row" in out


def test_index_coverage_catches_two_rows_sharing_one_section(tmp_path: Path, monkeypatch, capsys):
    # One section per indexed row, so two rows on one section means one of them has no
    # argument of its own -- and a reader following either lands on the other's answer.
    assert (
        run_index_coverage(
            tmp_path, monkeypatch, index_with("first", "first"), "## First\n\ntext\n"
        )
        == 1
    )
    assert "reached by 2 rows" in capsys.readouterr().out


def test_index_coverage_ignores_subsections(tmp_path: Path, monkeypatch):
    # `###` is a section's own structure, not a row's target. A row may point at one,
    # and an unreferenced one is not a defect.
    assert (
        run_index_coverage(
            tmp_path,
            monkeypatch,
            index_with("first"),
            "## First\n\ntext\n\n### A detail\n\ntext\n",
        )
        == 0
    )


def test_index_coverage_reads_only_section_8(tmp_path: Path, monkeypatch, capsys):
    # The sharpest one: a link from anywhere else in the index does not make a section
    # indexed. Section 7 cites `dependencies.md` in prose, so a slice that ran to the
    # end of the file would report coverage the index does not really have.
    index = "## 7. Delivery plan\n\nSee [it](indexed.md#first).\n\n" + index_with(
        "second", heading="## 8. Cross-block dependencies"
    )
    assert run_index_coverage(tmp_path, monkeypatch, index, "## First\n\n## Second\n") == 1
    assert "'## First' is reached by no row" in capsys.readouterr().out


def test_index_coverage_fails_when_the_table_is_gone(tmp_path: Path, monkeypatch, capsys):
    # Without its own branch this reports every section as an orphan, which reads as a
    # hundred defects instead of the one that is really there.
    assert run_index_coverage(tmp_path, monkeypatch, "## 8. Nothing\n", "## First\n") == 1
    assert "no section 8 table" in capsys.readouterr().out


def test_index_coverage_fails_when_a_file_is_absent(tmp_path: Path, monkeypatch):
    import check_doc_links

    monkeypatch.setattr(check_doc_links, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(check_doc_links, "INDEX", "gone.md")
    monkeypatch.setattr(check_doc_links, "INDEXED", "also-gone.md")
    assert check_doc_links.index_coverage() == 1


def test_the_shipped_index_reaches_every_section():
    # The gate over the real pair, so a rename in either file fails here as well as in
    # check_all.py -- the same reason check_no_float_money is run over its own source.
    import check_doc_links

    assert check_doc_links.index_coverage() == 0
    assert len(check_doc_links.index_rows()) > 100


# -- check_skills -------------------------------------------------------------


# The frontmatter parser moved into `app.agent.skills` in Unit 31, so the gate and
# the runtime cannot disagree about what a file says, and it raises rather than
# returning None. Its tests moved with it, to `tests/unit/test_skills.py`, together
# with every other rule of that gate -- each of which is a defence, and none of
# which had ever been watched fire, because there were no skills to fire it on.


def test_token_estimate_counts_cjk_heavier_than_ascii():
    # Approximate, not exact: CJK about 1 char per token, ASCII about 4.
    assert estimate_tokens(_CJK * 100) > estimate_tokens("a" * 100)
    assert estimate_tokens("a" * 400) == 100


# -- check_all: a skipped check must never be reported as a pass ---------------


def test_skills_gate_skips_when_the_package_is_absent(tmp_path: Path):
    """The original regression, kept: check_skills.py used to exit 0 before Block 05
    and check_all reads status from the exit code, so this gate printed PASS while
    checking nothing. Absent is not OK, in gate output as much as in the domain model.

    The condition it reads has moved. Skills live at `app/agent/skills/`, because that
    is a path the Dockerfile copies; a repo-root `skills/` would have been absent from
    every container with no symptom other than a model that had forgotten how to work.
    """
    result = decide_skills_gate(tmp_path)
    assert result is not None
    assert result.status == SKIP
    assert result.status != PASS


def test_skills_gate_runs_for_real_once_the_package_exists(tmp_path: Path):
    (tmp_path / "app" / "agent" / "skills").mkdir(parents=True)
    # None means "no pre-supplied result" -- the caller runs the subprocess.
    assert decide_skills_gate(tmp_path) is None


def test_the_shipped_skills_sit_where_the_image_looks():
    """Not a style point. The Dockerfile copies `app/`, `migrations/`, `schemas/`,
    `fixtures/` and `alembic.ini` and nothing else, so a skills directory anywhere
    else is missing at runtime while every test on a developer machine passes."""
    dockerfile = (REPO_ROOT / "Dockerfile").read_text(encoding="utf-8")
    copied = [
        line.split()[-2] for line in dockerfile.splitlines() if line.startswith("COPY --chown")
    ]
    assert "app/" in copied
    assert (REPO_ROOT / "app" / "agent" / "skills").is_dir()


# -- the free-tier data boundary ------------------------------------------------


def test_the_one_shot_driver_cannot_be_pointed_at_another_user():
    """A product boundary, guarded the way the cross-block rule requires: a new
    defence lands with a test.

    Google's terms for the unpaid tier say submitted content is used to improve
    its products and that human reviewers may read it, and instruct callers not
    to send personal information. Holdings never enter a prompt directly, but tool
    *results* do -- a quote list plus an alert state is a portfolio described. So
    `try_agent_turn.py` runs as the seeded demo user and takes no user argument.

    True by construction today. This is what stops a later "make it configurable"
    change from removing the boundary without anyone noticing it was one.
    """
    source = (REPO_ROOT / "scripts" / "try_agent_turn.py").read_text(encoding="utf-8")

    assert "DEMO_USER = 1" in source
    assert "async def one_turn(question: str, *, trigger: str)" in source, (
        "one_turn grew a parameter; if that parameter is a user id, the free-tier "
        "boundary in ARCHITECTURE.md no longer holds"
    )
    assert "user_id=DEMO_USER" in source


def test_the_chat_endpoint_cannot_be_pointed_at_another_user():
    """The same boundary, now that a second driver exists and this one is reachable
    over HTTP.

    The script's version of this test guarded a file nobody but a developer runs.
    An endpoint is different in kind: a `user_id` in a body, a query parameter or a
    header would be the smallest possible change that removes the boundary, and it
    would look like a feature.
    """
    source = (REPO_ROOT / "app" / "api" / "v1" / "chat.py").read_text(encoding="utf-8")

    assert "DEMO_USER = 1" in source
    assert "user_id=DEMO_USER" in source

    # The request body is the likeliest place a user id would arrive, and this used to
    # be a substring test over the text of `class ChatRequest` -- which included its
    # docstring, and could therefore be tripped by the sentence explaining the rule
    # rather than by code breaking it. It already had to strip `user_message` out to
    # work at all, and Unit 45 is where the cost landed: the class gained a paragraph
    # about continuing a thread, and any phrasing containing "the user" would have
    # failed this gate with a message about a user-shaped field. A defence that can
    # only be satisfied by avoiding a word is a defence that gets worked around.
    #
    # So it reads field names off the AST, through the same `_body_fields` the other
    # modules' gate uses -- whose own docstring records why: an assertion over source
    # text can be satisfied, or tripped, by prose.
    for field in _body_fields(source):
        assert "user" not in field.lower(), (
            f"ChatRequest grew the field {field!r}; the free-tier boundary in "
            "ARCHITECTURE.md requires the subject to be the fixed id, not something posted"
        )

    # And every `user_id=` in the module reads the constant. `conversation_id` arrives
    # from a body and is a surrogate id, which is the one shape that can point at
    # another user's row while looking ordinary -- what keeps it inside the boundary is
    # `store/conversations.thread_for` carrying the owner in its `WHERE`, which this
    # gate cannot see. `tests/contract/test_chat_sse.py` points the route at another
    # user's thread and asserts a refusal, because that is the half a text scan misses.
    for call in re.findall(r"user_id=(\w+)", source):
        assert call == "DEMO_USER", (
            f"a handler in chat.py passes user_id={call}; the free-tier boundary "
            "requires the constant"
        )


# Every `/v1` module that answers for one user, and the handlers each is allowed to have.
#
# A dict rather than two copies of one test, because the boundary is identical and the failure
# mode of a copy is that only one of them gets updated. The handler set is asserted rather than
# discovered so that adding an endpoint fails here first: the point is that somebody re-reads
# the boundary deliberately rather than inheriting it.
USER_SCOPED_ENDPOINTS = {
    # Unit 39 added `add_txn`, the sixth handler and the module's **first write** -- and
    # the first anywhere on this API that changes what the user owns rather than what a
    # state machine has been told. Read deliberately, which is what this map is for: it
    # takes a request body, which every other module here refuses to, so the body's own
    # field names are checked below rather than the class being banned outright.
    # Unit 42 added `reverse_txn`, the seventh handler and the second write. Read
    # deliberately: it takes a **surrogate id** in its body, which no other route in this
    # module does, and a surrogate id in a body is the one thing that can point at another
    # user's row while looking perfectly ordinary. What keeps it inside the boundary is not
    # this line but `store/ledger.txn_for_reversal`, whose `WHERE` carries the user -- and
    # a scoped read is why "no such row" and "not yours" are one answer here.
    # Unit 43 added three: `all_accounts` and the two account writes. Read deliberately.
    # `all_accounts` is the one worth pausing on -- it returns rows `accounts` filters out,
    # so it is a *wider* read than the endpoint beside it, and the thing keeping it inside
    # the boundary is that neither takes a user. `deactivate_account` takes a surrogate id
    # in its **path**, which no other handler in this module does, and what makes that safe
    # is `store/ledger.account_by_id` carrying the user in its `WHERE`.
    # Unit 55 added `bars`, and its answer to this question is different from every other
    # handler in this module -- which is the reason to write it down rather than to add the
    # name. A daily close is a fact about an instrument and not about a holding: the same
    # series is correct for every user, `get_bars` reads `daily_bar` and nothing else, and
    # it takes no `account` because `not_held_in_scope` is not something that can be true
    # of a price. So there is no user boundary here to cross, and the `user_id` it accepts
    # is unread -- kept only so the signature matches its five neighbours rather than
    # inviting a reader to wonder which of two shapes a service function has.
    "positions.py": {
        "positions",
        "bars",
        "accounts",
        "all_accounts",
        "add_account",
        "deactivate_account",
        "pnl",
        "holding",
        "txns",
        "add_txn",
        "reverse_txn",
    },
    # Unit 39. The instrument catalogue is the least sensitive resource on this API -- a
    # table of symbols, owned by nobody -- and it is here anyway, because it answers one
    # per-user question: what "today" is, in `app_user.timezone`. The moment a route
    # accepts a user id, the boundary is a parameter for every field it returns, and the
    # harmless fields are how that arrives.
    #
    # Unit 40 added `venues` and `add_instrument`. Read deliberately, which is what this
    # map is for. `venues` touches no database at all and is per-build rather than
    # per-user, so it is the weakest member of this set -- and it stays in it, because a
    # module is either scoped or it is not, and an exemption per handler is how the next
    # one gets added without anybody re-reading anything. `add_instrument` is the seventh
    # write on this API and takes a **body**, which is what turned the old
    # "no BaseModel anywhere" assertion below into a check over field names.
    #
    # Unit 61 added `deactivate`. Read deliberately, and its answer is different in kind
    # from every other handler in this map: `instrument` has no `user_id` column, so this
    # write is not user-scoped at all -- switching an instrument off stops fetching it for
    # **everybody**. There is no boundary here to cross because there is no per-user row
    # to cross into, which is not the same as the boundary being safe. It is invisible
    # while there is one seeded user, and it is the sentence to re-read on the day there
    # is a second: `DEMO_USER` would not narrow this, and nothing else does either.
    "instruments.py": {"instruments", "venues", "add_instrument", "deactivate"},
    # Unit 60. The narrowest module here and the most personal: two handlers over one
    # column, and that column is where every alert and report mail is addressed. A
    # `user_id` parameter would be worse than on any read in this map -- it would let a
    # caller redirect somebody else's notifications to an address of their choosing,
    # which is a write whose effect is invisible on the page it was made from.
    #
    # It is in this map at all because the previous unit added it and the gate could not
    # see it: the parametrisation is over the modules named here, so a whole new router
    # is guarded by nothing until somebody writes it down. That is the same shape the map
    # exists to prevent one handler at a time, one level up.
    "user.py": {"contact", "put_contact"},
    # Unit 18. `alerts.py` carries the same `DEMO_USER` and the API's **first write**, and a
    # `user_id` parameter is worse on a write than on a read: it would let one caller
    # acknowledge another user's alert, which is a different class of thing from reading one.
    # Unit 27 added the portfolio-scoped pair. Read deliberately, which is what this
    # map is for: `portfolio_ack` is a second write, and it resolves *less* than the
    # instrument ack does -- no symbol to look up -- so `DEMO_USER` is the only thing
    # standing between a rule key and somebody else's alert.
    # Unit 52 added `add_rule` and `retire`, this module's first two writes and the first
    # anywhere that creates a rule rather than moving a state machine one already made.
    # Read deliberately, and there are two things to have read.
    #
    # `add_rule` takes a body carrying `account_id`, a surrogate id -- the same shape
    # `reverse_txn` is annotated for above, and the same answer: what keeps it inside the
    # boundary is not this line but `services/alerts.create_rule` reading `all_accounts`
    # for `DEMO_USER` and refusing an id that is not in it. A rule about somebody else's
    # account is `unknown_account`, not a written row.
    #
    # `retire` takes a **rule key** in its path, which reads like a natural key and is one
    # only per user: `alert_rule` is `UNIQUE (user_id, rule_key) WHERE is_current`, so
    # `store/alerts.retire_rule` carries the user in its `WHERE` and a key belonging to
    # another user updates zero rows. Same reasoning as `current_rules`, which says a
    # statement keyed on a rule key alone looks complete while being unscoped.
    "alerts.py": {
        "alerts",
        "alert_detail",
        "ack",
        "portfolio_alert_detail",
        "portfolio_ack",
        "add_rule",
        "retire",
    },
    # Unit 29c. Read-only, and the most concentrated payload on this API: one
    # response carries a period's opening and closing value, its external flows,
    # every holding's average weight and period return, and what opened and closed.
    # A `user_id` here would not leak a quote, it would leak a portfolio.
    #
    # `report` and `report_csv` both take a caller-supplied **id**, which the other
    # modules deliberately avoid. That is safe only because `store/report.fetch`
    # and `list_for_user` put `AND user_id = %s` in the statement -- the scope is in
    # the SQL rather than in the URL. `test_reports_api.py` points the endpoint at
    # another user's report and asserts a refusal, because this gate cannot see a
    # missing `WHERE` clause.
    "reports.py": {"reports", "report", "report_csv"},
}


def _body_fields(source: str) -> list[str]:
    """Every annotated field on every Pydantic model declared in one module.

    The AST rather than a regex, for the reason `docs/LESSONS.md` records about an
    assertion over source text: a check that reads prose can be satisfied -- or tripped --
    by the comment explaining the rule rather than by the code obeying it.
    """
    fields: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.ClassDef):
            continue
        if not any(isinstance(base, ast.Name) and base.id == "BaseModel" for base in node.bases):
            continue
        for statement in node.body:
            if isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name):
                fields.append(statement.target.id)
    return fields


@pytest.mark.parametrize("module", sorted(USER_SCOPED_ENDPOINTS))
def test_no_v1_endpoint_can_be_pointed_at_another_user(module: str):
    """The same boundary on every module that answers for one user.

    It covered `positions.py` alone until Unit 18 added a second such module -- and a copy of
    this test for the new one would have been the shape this file is otherwise about: two
    guards, one of which gets updated. So it is parametrised over a declared map, and the map
    is what a reviewer reads.

    Chat carries a portfolio into a prompt as tool results; this one returns it
    directly, so a `user_id` query parameter is one line, reads as an obvious
    generalisation, and is the whole boundary.

    ## This used to assert the signature was empty, and that was a proxy

    "No parameters at all" stood in for "not a user id", and it held only while the
    endpoint happened to need none. Unit 13 gave it `account`, which is a legitimate
    scope inside one user's own data -- and the gate failed, correctly reporting a
    parameter and wrongly implying the boundary had moved.

    It names the two forbidden parameters instead. Blunter proxies fail in whichever
    direction is convenient: too loose and they miss the thing, too tight and they fire
    on work that is fine, and the second is worse because the fix under time pressure is
    to delete the gate. `as_of` is here beside `user_id` for a reason of its own -- it
    would mean the *ledger* date while a reader would take it for the price date, which
    is why the tool layer refuses it rather than accepting it and meaning something else.
    """
    source = (REPO_ROOT / "app" / "api" / "v1" / module).read_text(encoding="utf-8")

    assert "DEMO_USER = 1" in source
    assert "user_id=DEMO_USER" in source

    # **Every handler in the module, not just `positions`.** This named one until Unit 17
    # added two more, and the module's own docstring claims "a gate test asserts this module
    # does not grow one" -- of the module, not of one function. Two endpoints taking a
    # caller-supplied symbol were ungated for the invariant the file says it holds. Discovering
    # the parameters rather than listing them is what makes a sixth endpoint covered by
    # default; a list would need editing, and the edit is the step that gets skipped.
    # The closing paren is deliberately not anchored to the line start: `accounts` has a
    # single-line signature, and an anchored pattern let its match run on to consume `pnl`'s
    # terminator -- so `pnl` went unfound and therefore unchecked. A gate that silently covers
    # four of five endpoints is the blunt-proxy failure this docstring is already about.
    handlers = re.findall(r"^async def (\w+)\((.*?)\) -> ", source, re.M | re.S)
    assert {name for name, _ in handlers} == USER_SCOPED_ENDPOINTS[module], (
        f"{module}'s endpoint set changed: {sorted(name for name, _ in handlers)}. Add the new "
        "one to USER_SCOPED_ENDPOINTS deliberately, so the boundary is re-read rather than "
        "assumed"
    )
    for name, signature in handlers:
        for forbidden in ("user_id", "as_of"):
            assert f"{forbidden}:" not in signature, (
                f"the {name} endpoint grew a {forbidden} parameter; the contract in "
                "ARCHITECTURE.md no longer holds"
            )

    # And every handler passes the fixed user id rather than one it was given. `symbol` and
    # `account` are legitimate scopes *inside* one user's data; what must never appear is a
    # `user_id=` reading anything but the constant.
    for call in re.findall(r"user_id=(\w+)", source):
        assert call == "DEMO_USER", (
            f"a handler in {module} passes user_id={call}; the free-tier boundary requires the "
            "constant"
        )

    # And no request body may carry a user-shaped field. A body is where this is tempting:
    # a JSON object naming the subject reads as tidier than two path segments, and one extra
    # field in it is the whole boundary.
    #
    # This used to be `"BaseModel" not in source`, which is a proxy -- "no body at all" stood
    # in for "no user id in a body", and it held only while every module here happened to take
    # none. Unit 39's `POST /v1/txn` takes a real payload: a transaction is *content*, not
    # identity, and the ten fields it carries are the transaction rather than whose it is. The
    # blanket ban would have fired on correct work, which is the direction whose cheapest fix
    # is to delete the gate.
    #
    # Field names off the AST rather than out of the text, because a docstring explaining the
    # boundary contains the word "user" and a substring check cannot tell the explanation from
    # the violation. `chat.py`'s own version of this check was exactly that string test
    # until Unit 45, when a docstring about continuing a thread would have failed it;
    # it reads the AST through this same helper now.
    for field in _body_fields(source):
        assert "user" not in field.lower(), (
            f"a request body in {module} grew the field {field!r}; the free-tier boundary in "
            "ARCHITECTURE.md requires the subject to be the fixed id, not something posted"
        )

    # And the account scope may never widen past the one user. `get_portfolio` filters
    # on `user_id` in the same statement, so this is about the call site staying honest.
    #
    # Scoped to `positions.py`, because it is about a parameter only that module has. Applying
    # it everywhere would fail `alerts.py` for not taking an `account` -- a gate firing on
    # correct work, which is the blunt-proxy failure the docstring above is already about, and
    # the direction whose cheapest fix is to delete the gate.
    if module != "positions.py":
        return
    assert "user_id=DEMO_USER, account_id=account" in " ".join(source.split()), (
        "the account scope must be passed beside the fixed user id, so an account "
        "belonging to somebody else selects nothing rather than leaking a holding"
    )


def test_no_tool_takes_a_user_id_from_the_model():
    """The same boundary at the layer where it matters most.

    `get_positions` returns holdings -- the thing the free-tier rule is actually
    about. A `user_id` argument on it would be a user id the *model* supplies, and a
    model can hallucinate an integer as easily as it can quote one. So the two
    user-scoped tools declare no properties at all and set
    `additionalProperties: false`, which makes the schema itself the refusal rather
    than a check inside a handler.

    Asserted against the built registry rather than by reading source, so a schema
    assembled some other way is still caught.
    """
    registry = default_registry(None, None, 1, MemoryTurnStore())  # type: ignore[arg-type]

    for spec in registry.definitions():
        properties = spec["input_schema"].get("properties", {})
        offenders = [name for name in properties if "user" in name.lower()]
        assert not offenders, (
            f"tool {spec['name']} accepts {offenders}; a user id the model can pass is "
            "a user id the model can get wrong, and the free-tier boundary in "
            "ARCHITECTURE.md depends on the user coming from the run's own context"
        )

    scoped = {d["name"]: d for d in registry.definitions()}
    for name in ("get_positions", "get_alert_status"):
        schema = scoped[name]["input_schema"]
        assert schema.get("properties") == {}, f"{name} should take no arguments"
        assert schema.get("additionalProperties") is False, (
            f"{name} must refuse unknown arguments in its schema, not in its handler"
        )


def test_the_chat_endpoint_requires_the_internal_token():
    """Auth is on the router, not on one handler, so a route added later inherits
    it. A per-handler dependency is one copy-paste away from an open endpoint."""
    source = (REPO_ROOT / "app" / "api" / "v1" / "chat.py").read_text(encoding="utf-8")

    assert "dependencies=[Depends(require_internal_token)]" in source
