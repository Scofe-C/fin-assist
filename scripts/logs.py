"""Read the stack's logs as one timeline, and find the errors in them.

    uv run python scripts/logs.py                       # last 15m, everything
    uv run python scripts/logs.py --errors              # WARNING and above
    uv run python scripts/logs.py --trace 97d49ef54e10  # one chain, all processes
    uv run python scripts/logs.py --service worker --since 2h
    uv run python scripts/logs.py --grep outbox --since 24h

THIS IS NOT A GATE. It shells out to `docker compose`, so it needs the stack up
and is never added to check_all.py or to CI.

## Why this exists

ARCHITECTURE.md states as a skeleton-acceptance criterion that "one X-Trace-Id
must grep out the full chain across six processes". That acceptance was passed by
hand and left no tool behind, so the only way to follow one trace was to run
`docker compose logs` against each service in turn and merge the results by eye.
`logging_setup.py` had already done the hard half -- every record carries
`trace_id` as a top-level field precisely so it is greppable as structure -- and
nothing read it back.

## One timeline, ordered by the record's own timestamp

The point of the tool is the merge. `docker compose logs` groups by service and
interleaves the streams as they happen to arrive, which is exactly the wrong shape
for "what happened around 14:53" across six processes.

Ordering uses the record's own `ts` when there is one and Docker's receive time
otherwise, and says which it used. That is the same distinction the price path
draws between `as_of` and when a row was stored: a record's timestamp is when the
event happened, and Docker's is when the daemon saw the line. They differ under
load, and under load is when this tool gets used.

## Unparseable lines are shown, never dropped

Four of the nine services -- postgres, redis, mailhog, pgweb -- are third-party
images that emit plain text, not this project's JSON. A tool that quietly kept
only the lines it could parse would hide the database's own errors, which is the
first thing a reader wants when the application is failing to talk to it.

So a line that is not JSON is carried through as `raw`, and the footer reports how
many there were. `--json-only` exists for when somebody genuinely wants just the
application's records, and then the count still gets printed -- because a filtered
line and an absent line are different things, and this codebase does not conflate
them anywhere else either.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = REPO_ROOT / "compose.dev.yml"

# stdlib logging's order. Used to make --level a threshold rather than an equality
# test, so `--level WARNING` includes the ERRORs a reader is really looking for.
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# `docker compose logs --timestamps` writes `service-1  | <rfc3339> <line>`. The
# separator is a pipe with surrounding spaces; a service name cannot contain one.
PREFIX_RE = re.compile(r"^(?P<service>[^|]+?)\s*\|\s?(?P<rest>.*)$", re.S)
DOCKER_TS_RE = re.compile(r"^(?P<ts>\d{4}-\d\d-\d\dT[\d:.]+Z?)\s(?P<rest>.*)$", re.S)

# Fields printed on their own rather than swept into the trailing extras. `ts`,
# `level` and `msg` are the columns; `logger` is the origin and `trace_id` is the
# thing this tool exists to follow.
HEADLINE = ("ts", "level", "msg", "logger", "trace_id")

# A level read out of a third-party image's plain text, best effort.
#
# This exists because the first version of this tool kept *every* unparsed line
# under `--errors`, on the reasoning that postgres reporting a fatal in plain text
# carries no `level` field to threshold on. True, and applied far too bluntly:
# uvicorn's access log is also plain text, so `--errors` over 90 minutes returned
# 3,120 "matches" of which 2,966 were `GET /healthz 200 OK` and the thirteen real
# warnings were unfindable. A filter that fires in whichever direction is
# convenient is the shape this repository keeps paying for.
#
# So a raw line gets a level when one is discoverable, and only genuinely
# levelless lines need the keep-or-drop judgement below. postgres writes
# `LOG:`/`WARNING:`/`ERROR:`/`FATAL:`/`PANIC:`, redis writes `# WARNING`, uvicorn
# writes `INFO:` -- which is exactly the line this has to be able to exclude.
RAW_LEVEL_RE = re.compile(
    r"\b(?P<level>DEBUG|INFO|NOTICE|LOG|WARN(?:ING)?|ERROR|FATAL|PANIC|CRITICAL)\b[: ]",
    re.I,
)

# How a third-party level name maps onto stdlib's ladder. `LOG` and `NOTICE` are
# postgres's ordinary chatter and belong at INFO, not above it.
RAW_LEVEL_ALIASES = {
    "LOG": "INFO",
    "NOTICE": "INFO",
    "WARN": "WARNING",
    "FATAL": "CRITICAL",
    "PANIC": "CRITICAL",
}

# Words that mean trouble in text carrying no level word at all -- a bare Python
# traceback being the one that matters most, since that is what an unhandled
# exception in a third-party entrypoint looks like.
RAW_TROUBLE_RE = re.compile(
    r"Traceback \(most recent call last\)|Exception|refused|timed out", re.I
)


def raw_level(text: str) -> str | None:
    """The level a plain-text line reports, or None if it reports none."""
    match = RAW_LEVEL_RE.search(text)
    if match is None:
        return None
    name = match["level"].upper()
    return RAW_LEVEL_ALIASES.get(name, name)


@dataclass(frozen=True, slots=True)
class Record:
    service: str
    # The ordering key. Always populated: the record's own `ts` when it parsed,
    # Docker's receive time otherwise.
    when: str
    # False when `when` came from Docker rather than from the record. Reported,
    # because "this is when it happened" and "this is when the daemon saw it" are
    # different claims and the tool should not make the stronger one by default.
    own_timestamp: bool
    level: str
    msg: str
    logger: str
    trace_id: str
    extras: dict[str, object] = field(default_factory=dict)
    # The line as it arrived, kept for non-JSON records where it is all there is.
    raw: str = ""
    # Whether this came out of `json.loads` as one of our own records.
    #
    # An explicit field rather than `not self.raw`, which is what it was and which
    # was wrong: a blank line has an empty `raw`, so it read as *parsed*, picked up
    # an empty `level`, and reached the "an unrecognised level is not evidence of
    # being below one" branch -- so every blank continuation line postgres emits
    # survived `--errors`. Deriving a positive fact from the absence of a value is
    # the exact mistake this codebase has a rule about.
    parsed: bool = False


def read_logs(services: list[str], since: str) -> list[str]:
    """Every line docker will give us, prefixed with the service and a timestamp."""
    cmd = [
        "docker", "compose", "-f", str(COMPOSE_FILE), "logs",
        "--no-color", "--timestamps", "--since", since,
    ]
    cmd.extend(services)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        # The overwhelmingly likely cause is the stack being down, and saying so
        # beats printing docker's own wording about a project having no containers.
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        raise SystemExit(
            "docker compose logs failed. Is the stack up?\n  "
            + "\n  ".join(detail[-3:] or ["no output"])
        )
    return proc.stdout.splitlines()


def parse_line(line: str) -> Record | None:
    """One output line to a Record, or None for a blank or a bare separator."""
    if not line.strip():
        return None
    match = PREFIX_RE.match(line)
    if match is None:
        # No service prefix at all. Rather than discard it -- the rule this module
        # is built on -- attribute it to nothing and keep the text.
        return Record(
            service="?", when="", own_timestamp=False, level="", msg="",
            logger="", trace_id="", raw=line,
        )

    service = match["service"].strip()
    rest = match["rest"]

    docker_ts = ""
    stamped = DOCKER_TS_RE.match(rest)
    if stamped is not None:
        docker_ts, rest = stamped["ts"], stamped["rest"]

    body = rest.strip()
    if not body:
        return None
    if not (body.startswith("{") and body.endswith("}")):
        return Record(
            service=service, when=docker_ts, own_timestamp=False, level="",
            msg="", logger="", trace_id="", raw=body,
        )
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        # Looked like JSON and is not. A truncated line is the usual reason, and
        # a truncated log line is itself worth seeing.
        return Record(
            service=service, when=docker_ts, own_timestamp=False, level="",
            msg="", logger="", trace_id="", raw=body,
        )
    if not isinstance(payload, dict):
        return Record(
            service=service, when=docker_ts, own_timestamp=False, level="",
            msg="", logger="", trace_id="", raw=body,
        )

    own = str(payload.get("ts") or "")
    return Record(
        service=service,
        parsed=True,
        when=own or docker_ts,
        own_timestamp=bool(own),
        level=str(payload.get("level") or ""),
        msg=str(payload.get("msg") or ""),
        logger=str(payload.get("logger") or ""),
        trace_id=str(payload.get("trace_id") or ""),
        extras={k: v for k, v in payload.items() if k not in HEADLINE},
    )


def matches(
    record: Record,
    *,
    min_level: str | None,
    trace: str | None,
    pattern: re.Pattern[str] | None,
    json_only: bool,
) -> bool:
    """Whether a record survives the filters.

    The interesting case is an unparsed line under a level filter. It has no
    `level` field, and the two wrong answers are symmetrical: drop them all and
    postgres reporting a fatal in plain text -- the single most useful line in the
    file -- disappears from `--errors`; keep them all and uvicorn's access log
    buries every real warning, which is what the first version of this did.

    So the level is read out of the text when the text states one, and only a line
    stating none needs a judgement. There it is dropped from the display and
    **counted in the footer**, because a filtered line and an absent line are
    different things and this codebase does not conflate them anywhere else.
    """
    if json_only and not record.parsed:
        return False

    if pattern is not None:
        haystack = record.raw if not record.parsed else " ".join(
            [record.msg, record.logger, record.trace_id, json.dumps(record.extras, default=str)]
        )
        if not pattern.search(haystack):
            return False

    if trace is not None:
        # A prefix match, so a reader can paste the first few characters of a
        # trace id out of a log line without hunting for the whole thing.
        if not record.trace_id.startswith(trace):
            return False

    if min_level is not None:
        level = level_of(record)
        if level is None:
            # No level to compare against. Not silently equivalent to "below the
            # threshold" -- the caller is told how many of these there were.
            return False
        if level not in LEVELS:
            # An unrecognised level is not evidence of being *below* one, so a
            # record labelled something this tool has never heard of is shown
            # rather than hidden. Note this is reached only for a non-empty level:
            # an absent one went down the branch above. Conflating the two is what
            # let one of our own records with no `level` field survive `--errors`,
            # which is the missing-versus-unrecognised distinction that this
            # codebase draws everywhere else.
            return True
        if LEVELS.index(level) < LEVELS.index(min_level):
            return False

    return True


def level_of(record: Record) -> str | None:
    """The level to threshold this record on, or None if it states none.

    One function so that `matches` and the footer count cannot disagree about
    which records a level filter was unable to judge -- the two-producers-of-one-
    field shape that has cost this project four separate defects.
    """
    if record.parsed:
        # `""` means the JSON carried no `level` key. Absent, not unrecognised.
        return record.level or None
    return raw_level(record.raw) or ("ERROR" if RAW_TROUBLE_RE.search(record.raw) else None)


# Width of the timestamp field, and of the service field beside it.
#
# The service column was 9, which never fitted: `postgres-1` and `streamer-1`
# are 10, and Unit 35's `streamer-equities-1` is 19. Being a *minimum* width,
# too small misaligns rather than truncating -- so nothing broke and nothing
# said anything either. Pinned against compose by
# tests/unit/test_compose_streamers.py, so a longer service name fails there
# rather than quietly stepping the column again.
TIMESTAMP_COLUMN = 27
SERVICE_COLUMN = 19
# Where a continuation line starts: timestamp, the own-timestamp mark, the
# service, and the space before the level. Derived, because it used to be the
# literal 38 -- which is 27 + 1 + 9 + 1 written down a second time, and this
# repo has already paid four times for one rule living in two literals.
CONTINUATION_INDENT = TIMESTAMP_COLUMN + 1 + SERVICE_COLUMN + 1


def format_record(record: Record, *, show_extras: bool) -> str:
    when = record.when or "-" * TIMESTAMP_COLUMN
    # A tilde marks a Docker receive time standing in for a missing record
    # timestamp, so the two are never silently presented as the same thing.
    mark = " " if record.own_timestamp else "~"
    head = f"{when[:TIMESTAMP_COLUMN]:<{TIMESTAMP_COLUMN}}{mark}{record.service:<{SERVICE_COLUMN}}"
    if not record.parsed:
        return f"{head} {'raw':<8} {record.raw}"

    line = f"{head} {record.level:<8} {record.msg}"
    if record.trace_id:
        line += f"  [{record.trace_id[:12]}]"
    if show_extras and record.extras:
        rendered = " ".join(f"{k}={json.dumps(v, default=str)}" for k, v in record.extras.items())
        line += f"\n{'':>{CONTINUATION_INDENT}}{rendered}"
    return line


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--since", default="15m", help="docker duration or timestamp (default 15m)")
    ap.add_argument("--service", action="append", default=[], help="repeatable; default all")
    ap.add_argument(
        "--level",
        choices=LEVELS,
        default=None,
        help="minimum level, as a threshold rather than an equality test",
    )
    ap.add_argument(
        "--errors",
        action="store_true",
        help="shorthand for --level WARNING; unparsed lines are kept, see --json-only",
    )
    ap.add_argument("--trace", default=None, help="trace id or a prefix of one")
    ap.add_argument("--grep", default=None, help="regex over the message and the extras")
    ap.add_argument("--json-only", action="store_true", help="drop lines that are not our JSON")
    ap.add_argument("--no-extras", action="store_true", help="one line per record")
    ap.add_argument("--limit", type=int, default=200, help="print at most this many (0 for all)")
    args = ap.parse_args(argv)

    min_level = "WARNING" if args.errors and args.level is None else args.level
    pattern = re.compile(args.grep, re.I) if args.grep else None

    lines = read_logs(args.service, args.since)
    parsed = [r for r in (parse_line(line) for line in lines) if r is not None]

    kept = [
        r for r in parsed
        if matches(
            r, min_level=min_level, trace=args.trace, pattern=pattern, json_only=args.json_only
        )
    ]
    # One timeline. Records with no timestamp at all sort first rather than being
    # dropped to the end, because they are usually a container's first output.
    kept.sort(key=lambda r: (r.when == "", r.when))

    shown = kept if args.limit == 0 else kept[-args.limit:]
    for record in shown:
        print(format_record(record, show_extras=not args.no_extras))

    unparsed_total = sum(1 for r in parsed if not r.parsed)
    unparsed_kept = sum(1 for r in kept if not r.parsed)
    # Plain-text lines stating no level at all, which a level filter cannot judge
    # and therefore drops. Counted so that dropping them is visible rather than
    # merely true.
    levelless = sum(1 for r in parsed if level_of(r) is None)
    print()
    print(
        f"{len(shown)} shown of {len(kept)} matched, from {len(parsed)} line(s) "
        f"since {args.since}"
    )
    # Stated whether or not any were filtered out: a reader needs to know that a
    # quarter of the stack does not speak this format, so an empty --errors run is
    # not read as "postgres reported nothing".
    print(
        f"non-JSON lines: {unparsed_kept} shown, {unparsed_total} present "
        f"(postgres, redis, mailhog and pgweb are third-party images and log plain text)"
    )
    if min_level is not None and levelless:
        print(
            f"{levelless} line(s) state no level at all and were not judged against "
            f"--level {min_level}. Mostly third-party text; a record of ours in that "
            f"count means it logged without a level. Use --grep to search them."
        )
    if not args.no_extras and any(not r.own_timestamp for r in shown):
        print("~ marks Docker's receive time standing in for a missing record timestamp")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
