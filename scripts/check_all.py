"""Run every local check in one command. Same behaviour on Windows and Linux.

    uv run python scripts/check_all.py
    uv run python scripts/check_all.py --fast     # skip anything needing services

This is what guards a commit locally. `.github/workflows/ci.yml` runs most of
these rows too and enumerates which; four here are not there.

Three outcomes, deliberately kept distinct: PASS, FAIL, and SKIP. A skipped
check is never reported as a pass. That distinction is the whole point --
during Unit 1 a contract fixture swallowed every exception into pytest.skip,
which disguised a genuine driver bug as "no Postgres running" and printed a
green "14 skipped". Absent and OK must not share a representation, in test
output exactly as much as in the domain model.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parent.parent
FRONTEND = REPO_ROOT / "frontend"

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"

DEFAULT_TEST_DB = "postgresql://fin:fin@localhost:5432/fin"
# Database 0 here on purpose: the fixtures rewrite the path to /15 themselves,
# and this constant is only ever used to ask whether the server answers.
DEFAULT_TEST_REDIS = "redis://localhost:6379/0"


@dataclass
class Result:
    name: str
    status: str
    duration_ms: int  # int, not float -- the no-float gate applies here too
    note: str = ""


def postgres_reachable(url: str) -> bool:
    """TCP-level probe only. Cheap, and enough to decide whether to run the
    contract suite; the suite itself reports any deeper failure."""
    return _reachable(url, 5432)


def redis_reachable(url: str) -> bool:
    """The same probe, for Redis.

    Thirty-five contract tests take a `redis_client` fixture that skips when Redis
    is unreachable, so a run with Postgres up and Redis down printed PASS over a
    suite in which a third of the modules had skipped.
    """
    return _reachable(url, 6379)


# The stdout of the most recent child, for `run_counting_skips`. A module global
# rather than a return field because twelve callers do not want it and changing
# `Result` would put an unread string on every row.
_last_run_output: str = ""


def _reachable(url: str, default_port: int) -> bool:
    parsed = urlparse(url)
    host, port = parsed.hostname or "localhost", parsed.port or default_port
    try:
        with socket.create_connection((host, port), timeout=2):
            return True
    except OSError:
        return False


def _utf8_streams() -> None:
    """Make this script's own output UTF-8, whatever the console codepage says.

    `run()` already forces UTF-8 on every child, and that was only half the problem: the
    *parent* writes what it captured to `sys.stdout`, which on a Chinese Windows box is
    GBK. So a tool that fails and prints a non-ASCII character -- eslint's `x` glyph in
    its summary line -- raised `UnicodeEncodeError` from the reporting code, and a real
    lint failure was reported as a crash in the harness with the actual error nowhere on
    screen.

One shape this repository keeps hitting -- see ARCHITECTURE.md, "Source language".

    `errors="replace"` rather than strict: the job here is to show a failure, and a
    substituted glyph shows it while an exception hides it.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def run(name: str, cmd: list[str], cwd: Path | None = None) -> Result:
    global _last_run_output
    started = time.monotonic_ns()
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
    proc = subprocess.run(
        cmd, cwd=cwd or REPO_ROOT, env=env, capture_output=True, text=True, encoding="utf-8"
    )
    elapsed_ms = (time.monotonic_ns() - started) // 1_000_000
    # Kept so a caller can ask what a *passing* child said. `run` prints the output
    # of a failure and discards the output of a success, which is right for the twelve
    # static rows and wrong for the four pytest tiers, which have to know whether the
    # tests they just ran actually ran.
    _last_run_output = (proc.stdout or "") + (proc.stderr or "")
    if proc.returncode == 0:
        return Result(name, PASS, elapsed_ms)

    print(f"\n{'=' * 70}\nFAIL: {name}\n{'=' * 70}")
    sys.stdout.write(proc.stdout or "")
    sys.stderr.write(proc.stderr or "")
    return Result(name, FAIL, elapsed_ms, f"exit {proc.returncode}")


def skipped(name: str, why: str) -> Result:
    return Result(name, SKIP, 0, why)


_PYTEST_TALLY = re.compile(r"(\d+) (passed|skipped|failed)")


def run_counting_skips(name: str, cmd: list[str]) -> Result:
    """`run`, plus the one thing an exit code cannot say: how much of it ran.

    This exists because the row it serves reported PASS over a tier in which every
    golden case had skipped. `pytest` exits 0 when tests skip, the eval fixtures
    skip rather than fail when Postgres or Redis is unreachable, and the TCP probes
    above cannot see an authentication failure or a database still initialising --
    so a wrong password produced three skipped cases, a handful of passing loader
    tests that need no services, exit 0, and a green row.

A skip is reported as SKIP with the tally, and the tally travels on PASS as
    well: a PASS with no count cannot be told from a PASS over zero cases.
    """
    result = run(name, cmd)
    if result.status != PASS:
        return result
    tally = {kind: int(count) for count, kind in _PYTEST_TALLY.findall(_last_run_output)}
    ran, did_not = tally.get("passed", 0), tally.get("skipped", 0)
    note = f"{ran} passed" + (f", {did_not} skipped" if did_not else "")
    if did_not:
        return Result(name, SKIP, result.duration_ms, note + " -- a skipped case did not pass")
    if not ran:
        return Result(name, SKIP, result.duration_ms, "no tests ran at all")
    return Result(name, PASS, result.duration_ms, note)


def decide_skills_gate(repo_root: Path) -> Result | None:
    """Run the skill gate, or SKIP it if the package is not there at all.

    The skills live at `app/agent/skills/` because that is what the Dockerfile copies;
    a missing package is SKIP here and FAIL there, on purpose -- a developer with a
    broken checkout wants "did not run" and CI wants "broken". This function is what
    makes that difference, and it is the whole of it: `check_skills.py` calls a missing
    directory FAIL and exits 1, so the divergence is a deliberate downgrade rather
    than a gap being filled.
    """
    if (repo_root / "app" / "agent" / "skills").is_dir():
        return None
    return skipped("skill format", "no app/agent/skills/ in this checkout")


def main() -> int:
    _utf8_streams()
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--fast",
        action="store_true",
        help="skip checks that need Postgres or node_modules",
    )
    ap.add_argument(
        "--e2e",
        action="store_true",
        help="also run tests/e2e, which needs the full compose stack and takes minutes",
    )
    args = ap.parse_args()

    uv = shutil.which("uv") or "uv"
    results: list[Result] = []

    # -- static checks: no services, no network --------------------------------
    results.append(run("ruff", [uv, "run", "ruff", "check", "."]))
    results.append(
        run("no float money", [uv, "run", "python", "scripts/check_no_float_money.py"])
    )
    results.append(
        run("ascii source", [uv, "run", "python", "scripts/check_ascii_source.py"])
    )
    results.append(run("import-linter", [uv, "run", "lint-imports"]))
    results.append(
        run("openapi drift", [uv, "run", "python", "scripts/check_openapi_drift.py"])
    )
    results.append(
        run("frontend token", [uv, "run", "python", "scripts/check_frontend_token.py"])
    )
    # A text scan, so it needs no node_modules and belongs here rather than in the
    # frontend section: it must not be skippable. It lived only in ci.yml until
    # 2026-09-03 and was red on main for two units while this file printed 16/0/0.
    results.append(
        run("frontend money", [uv, "run", "python", "scripts/check_frontend_money.py"])
    )
    # Not skippable and not behind --fast: it reads two small JSON files, needs no
    # services, and guards the one directory the ASCII gate deliberately does not
    # scan. A missing zh key falls back to English silently, so nothing else fails.
    results.append(
        run(
            "message catalogues",
            [uv, "run", "python", "scripts/check_message_catalogues.py"],
        )
    )
    # Same shape as the catalogue gate above and placed beside it: two small files
    # read from disk, no services, and a failure that renders as success -- a dead
    # anchor still looks like a link, and every row of section 8 is one.
    results.append(
        run("doc links", [uv, "run", "python", "scripts/check_doc_links.py"])
    )
    # Pure, and the same command as the CI eval job, so a regression is red here first.
    results.append(
        run(
            "verifier corpus",
            [uv, "run", "python", "scripts/eval_verifier_corpus.py",
             "--check", "evals/reports/verifier_corpus.json"],
        )
    )
    presupplied = decide_skills_gate(REPO_ROOT)
    if presupplied is not None:
        results.append(presupplied)
    else:
        results.append(run("skill format", [uv, "run", "python", "scripts/check_skills.py"]))

    # -- unit tests: must pass with zero services running -----------------------
    # Counted for the reason the contract row is, and more so: this is the row with
    # no probe in front of it, so a tier that skipped its way to exit 0 has nothing
    # else to notice. Measured before tightening: 1847 passed, 0 skipped.
    results.append(
        run_counting_skips("pytest unit", [uv, "run", "pytest", "tests/unit", "-q"])
    )

    # -- contract tests: need a real Postgres ----------------------------------
    test_db = os.environ.get("TEST_DATABASE_URL") or DEFAULT_TEST_DB
    test_redis = os.environ.get("TEST_REDIS_URL") or DEFAULT_TEST_REDIS
    missing = None
    if not postgres_reachable(test_db):
        missing = f"no Postgres at {test_db} (docker compose up -d)"
    elif not redis_reachable(test_redis):
        # Named separately rather than folded into "no services": the two send an
        # operator to different places, and a third of the contract suite silently
        # skips on this one.
        missing = f"no Redis at {test_redis} (docker compose up -d)"

    if args.fast:
        results.append(skipped("pytest contract", "--fast"))
    elif missing is not None:
        results.append(skipped("pytest contract", missing))
    else:
        env_before = os.environ.get("TEST_DATABASE_URL")
        os.environ["TEST_DATABASE_URL"] = test_db
        # Counted, not just exit-coded: `redis_reachable`'s probe catches an absent
        # server, not a present one the tests skipped past anyway. Measured before
        # tightening: 437 passed, 0 skipped, so strictness costs nothing today. The
        # day a test earns a standing skip, this row goes SKIP and somebody has to
        # decide that on purpose rather than never notice.
        results.append(
            run_counting_skips("pytest contract", [uv, "run", "pytest", "tests/contract", "-q"])
        )
        if env_before is None:
            os.environ.pop("TEST_DATABASE_URL", None)

    # -- regime A: the eval tier, its own row ----------------------------------
    #
    # Its own row and not a line inside the contract suite: hidden there, an
    # unreachable service would report one SKIP for the whole tier and the absence
    # of the golden cases would be invisible. `run_counting_skips` reads the tally
    # out of pytest's own summary, because exit 0 is also what a tier of skips
    # produces.
    if args.fast:
        results.append(skipped("regime A eval", "--fast"))
    elif missing is not None:
        results.append(skipped("regime A eval", missing))
    else:
        results.append(
            run_counting_skips("regime A eval", [uv, "run", "pytest", "tests/eval", "-q"])
        )

    # -- e2e: needs the whole stack, and takes minutes --------------------------
    #
    # Opt-in rather than probe-and-run. The probe would succeed on any developer
    # machine with compose up, which is most of them, and would quietly turn a
    # 20-second gate run into a four-minute one -- the tier waits on the worker's
    # own scheduler by design. A SKIP that names the flag is honest; a check
    # nobody runs because the suite got slow is not.
    if not args.e2e:
        results.append(skipped("pytest e2e", "not requested (--e2e)"))
    else:
        # Thirteen skip sites across this tier -- six in `conftest.py` alone, gating on
        # Postgres, Redis, MailHog and the token. All of them exit 0, so a first run
        # against a half-configured stack would report PASS having asserted nothing.
        results.append(
            run_counting_skips("pytest e2e", [uv, "run", "pytest", "tests/e2e", "-q"])
        )

    # -- frontend --------------------------------------------------------------
    bin_dir = FRONTEND / "node_modules" / ".bin"
    suffix = ".cmd" if os.name == "nt" else ""
    eslint = bin_dir / f"eslint{suffix}"
    if args.fast:
        results.append(skipped("eslint", "--fast"))
    elif not eslint.exists():
        results.append(skipped("eslint", "frontend/node_modules missing (pnpm install)"))
    else:
        results.append(run("eslint", [str(eslint), "."], cwd=FRONTEND))

    # vitest covers the pure frontend modules only -- frame parsing, freshness,
    # money. No jsdom, no component rendering: a DOM test would assert what a
    # person reviewing the page asserts better, and would cost a second runtime.
    vitest = bin_dir / f"vitest{suffix}"
    if args.fast:
        results.append(skipped("vitest", "--fast"))
    elif not vitest.exists():
        results.append(skipped("vitest", "frontend/node_modules missing (pnpm install)"))
    else:
        results.append(run("vitest", [str(vitest), "run"], cwd=FRONTEND))

    # api-types.ts is generated from openapi.json and committed, because the
    # frontend image is built with ./frontend as its context and cannot reach the
    # spec. A committed generated file is one that can go stale, and a stale one
    # still type-checks.
    if args.fast:
        results.append(skipped("api types drift", "--fast"))
    elif not (bin_dir / f"openapi-typescript{suffix}").exists():
        results.append(
            skipped("api types drift", "frontend/node_modules missing (pnpm install)")
        )
    else:
        results.append(
            run("api types drift", [uv, "run", "python", "scripts/check_api_types_drift.py"])
        )

    # -- summary ---------------------------------------------------------------
    width = max(len(r.name) for r in results)
    print(f"\n{'=' * 70}")
    for r in results:
        secs, tenths = r.duration_ms // 1000, r.duration_ms % 1000 // 100
        timing = "     -" if r.status == SKIP else f"{secs:3d}.{tenths}s"
        note = f"  {r.note}" if r.note else ""
        print(f"  {r.status:4}  {r.name:<{width}}  {timing}{note}")

    failed = [r for r in results if r.status == FAIL]
    skips = [r for r in results if r.status == SKIP]
    total_ms = sum(r.duration_ms for r in results)
    print(f"{'=' * 70}")
    print(
        f"{len(results) - len(failed) - len(skips)} passed, "
        f"{len(failed)} failed, {len(skips)} skipped  "
        f"({total_ms // 1000}.{total_ms % 1000 // 100}s)"
    )
    if skips:
        print("Skipped checks did NOT pass -- they did not run.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
