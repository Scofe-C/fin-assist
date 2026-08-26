"""Dump the database to a file outside the Docker volume, and verify the dump.

The ledger is the only dataset in this system that cannot be re-fetched. Bars,
FX rates and ticks all rebuild from a provider; `txn` is hand-entered and
append-only, and a correction is a reversing row rather than an edit, so there
is no copy of it anywhere. Until this script existed there was no backup tooling
at all, while `compose.dev.yml`'s own header recommended `down -v` two lines
under `up` -- and `-v` deletes `pgdata`.

Two things it does that a bare `pg_dump` does not.

It **verifies**, always, with no flag to turn that off. `pg_restore --list` reads
the archive's table of contents, so a dump that was truncated by a full disk or a
container that went away mid-write fails here rather than three months from now
when it is the only copy. A check that can be skipped is a check that gets
skipped, and this file's whole reason for existing is a defect of that shape.

It writes **outside the volume it is backing up**. A dump stored in `pgdata` is
deleted by the same command that makes you need it. The default destination is
`backups/` in the repository, which is on the host filesystem and is gitignored;
`FIN_BACKUP_DIR` overrides it.

Deliberately not a gate: it needs a running database, and `scripts/check_all.py`
must pass with no services. It is a developer tool, like the fixture captures.

Restore is printed rather than performed. A restore is destructive and belongs to
a person who has decided to do it, not to a script that just took a backup.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
COMPOSE_FILE = REPO_ROOT / "compose.dev.yml"
SERVICE = "postgres"
DEFAULT_KEEP = 14
CONTAINER_TMP = "/tmp/fin-verify.dump"
STAMP = "%Y%m%dT%H%M%SZ"


def compose(*args: str) -> list[str]:
    return ["docker", "compose", "-f", str(COMPOSE_FILE), *args]


def dump(target: Path, user: str, database: str) -> int:
    """Custom-format dump, streamed out of the container in binary."""
    argv = compose(
        "exec", "-T", SERVICE,
        "pg_dump", "-U", user, "-d", database, "--format=custom", "--no-owner",
    )
    with target.open("wb") as handle:
        completed = subprocess.run(argv, stdout=handle, stderr=subprocess.PIPE)
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        print(f"FAIL pg_dump exited {completed.returncode}: {detail}")
    return completed.returncode


def verify(target: Path, user: str) -> bool:
    """Read the archive's table of contents back through pg_restore."""
    if target.stat().st_size == 0:
        print("FAIL the dump is empty")
        return False
    # The dump is written to a temp file inside the container before being
    # listed. `pg_restore --list /dev/stdin` looks like the obvious form and
    # fails with "did not find magic string in file header": a custom-format
    # archive has to be seekable, and the stdin `docker compose exec -T` hands
    # over is not. The dump itself was fine -- only the check was broken, which
    # is the failure mode this whole file exists to catch, met on its first run.
    argv = compose(
        "exec", "-T", SERVICE,
        "sh", "-c", f"cat > {CONTAINER_TMP} && pg_restore --list {CONTAINER_TMP}",
    )
    completed = subprocess.run(argv, input=target.read_bytes(), capture_output=True)
    subprocess.run(
        compose("exec", "-T", SERVICE, "rm", "-f", CONTAINER_TMP), capture_output=True
    )
    if completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        print(f"FAIL the dump is not readable: {detail}")
        return False
    entries = [
        line for line in completed.stdout.decode("utf-8", "replace").splitlines()
        if line and not line.startswith(";")
    ]
    if not entries:
        # The boring half. An archive with a valid header and no objects in it
        # restores cleanly to nothing, which is the failure this whole file is
        # about -- it looks exactly like success.
        print("FAIL the dump contains no objects")
        return False
    print(f"OK verified, {len(entries)} archive entries")
    return True


def prune(directory: Path, keep: int) -> None:
    dumps = sorted(directory.glob("fin-*.dump"))
    for stale in dumps[: max(0, len(dumps) - keep)]:
        stale.unlink()
        print(f"     pruned {stale.name}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--dir",
        default=os.environ.get("FIN_BACKUP_DIR", str(REPO_ROOT / "backups")),
        help="where to write; must not be inside the pgdata volume",
    )
    ap.add_argument("--keep", type=int, default=DEFAULT_KEEP, help="how many dumps to retain")
    ap.add_argument("--user", default=os.environ.get("POSTGRES_USER", "fin"))
    ap.add_argument("--database", default=os.environ.get("POSTGRES_DB", "fin"))
    args = ap.parse_args()

    directory = Path(args.dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime(STAMP)
    target = directory / f"fin-{stamp}.dump"

    print(f"     dumping {args.database} to {target}")
    if dump(target, args.user, args.database) != 0:
        target.unlink(missing_ok=True)
        return 1
    if not verify(target, args.user):
        # Kept, not deleted: an unreadable dump is evidence, and deleting it
        # would leave the failure with nothing to look at.
        print(f"     the unreadable dump is kept at {target}")
        return 1

    size_mb = target.stat().st_size / (1024 * 1024)
    print(f"OK {target.name}, {size_mb:.1f} MB")
    prune(directory, args.keep)

    print()
    print("To restore this into a fresh stack:")
    print("  docker compose -f compose.dev.yml up -d postgres")
    print(
        f"  docker compose -f compose.dev.yml exec -T {SERVICE} "
        f"pg_restore -U {args.user} -d {args.database} --clean --if-exists "
        f"< {target}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
