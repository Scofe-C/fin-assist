"""The first event-driven job kind, and the two things nothing else would catch.

`scheduler.validate_schedule()` is what turns an unimported handler into a startup
failure -- but it only checks that **scheduled** kinds have one. `backfill_instrument`
has no schedule at all, so an import dropped from
`app/services/jobs/handlers/__init__.py` would produce no error anywhere: creates would
keep succeeding, jobs would keep enqueuing, and every one of them would go `dead` for
lack of a handler while the instrument sat there with no history. That is the gap this
file stands in for.

The payload contract is the other half, and it is a **wire contract between two
deploys**: `extra="forbid"` makes an added field breaking backwards, `runner` calls an
invalid payload *permanent*, and `dead` is not undone by re-deploying. Eight jobs went
that way in Unit 29d, which is why every field carries a default.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pydantic
import pytest

from app.services.jobs import handlers  # noqa: F401  importing registers every handler
from app.services.jobs.handlers.backfill_instrument import DEFAULT_YEARS, KIND, Payload
from app.services.jobs.registry import lookup, registered_kinds

REPO_ROOT = Path(__file__).resolve().parents[2]
HANDLERS_INIT = REPO_ROOT / "app" / "services" / "jobs" / "handlers" / "__init__.py"


def _init_names() -> tuple[set[str], set[str]]:
    """What `handlers/__init__.py` imports, and what it exports, read off the AST.

    **Not** `dir(handlers)` and not `handlers.__all__` alone, and the reason is the
    defect this function exists because of. The first version of the test below asserted
    `KIND in registered_kinds()` -- and this module imports
    `app.services.jobs.handlers.backfill_instrument` at the top for `Payload`, which
    registers the handler as a side effect **and** binds it as an attribute of the parent
    package. So deleting the import from `__init__.py` left the test green: it was
    measuring its own import, not the package's.

    That is `docs/LESSONS.md`'s "an assertion over source text can pass off the prose it
    is asserting about", in its import-graph form -- a check satisfied by the thing doing
    the checking. Reading the file settles it, because a file cannot import something by
    being imported.
    """
    tree = ast.parse(HANDLERS_INIT.read_text(encoding="utf-8"))
    imported: set[str] = set()
    exported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "app.services.jobs.handlers":
            imported.update(alias.name for alias in node.names)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "__all__":
                    exported.update(
                        element.value
                        for element in getattr(node.value, "elts", [])
                        if isinstance(element, ast.Constant) and isinstance(element.value, str)
                    )
    return imported, exported


def test_the_handler_module_is_imported_by_the_package():
    """The one assertion `validate_schedule` cannot make for an event-driven kind.

    A handler that is never imported is a handler that does not exist, and for a kind
    with no schedule the only symptom is jobs going `dead` -- creates keep succeeding,
    enqueues keep happening, and every instrument sits there with no history.
    """
    imported, exported = _init_names()
    assert "backfill_instrument" in imported
    assert "backfill_instrument" in exported


def test_the_kind_is_registered_under_its_payload_model():
    """The other half: imported *and* wired to the right model.

    This one is satisfied by this file's own import, which is why it is not the whole
    check -- see `_init_names`. What it adds is that `register` got the payload type,
    which an import cannot tell you.
    """
    assert KIND in registered_kinds()
    registration = lookup(KIND)
    assert registration is not None
    assert registration.payload_model is Payload


def test_every_payload_field_has_a_default():
    """A payload written by yesterday's deploy has to validate against today's model.

    The rule `ARCHITECTURE.md` states for any job payload, asserted over the model rather
    than read off it: a field added without a default makes every queued row permanently
    invalid the moment the new code deploys, and the runner marks those `dead` rather
    than retrying them.
    """
    assert Payload().model_dump() == {"instrument_id": 0, "years": DEFAULT_YEARS}


def test_an_unknown_field_is_refused():
    """`extra="forbid"`, which is the other direction: a field the handler does not read
    means the enqueuer and the handler disagree, and that should surface rather than pass."""
    with pytest.raises(pydantic.ValidationError):
        Payload(instrument_id=3, years=1, months=2)


def test_the_default_instrument_id_is_one_no_row_can_have():
    """It is a default so the model stays backwards-compatible, and it is `0` so it can
    never name a real instrument -- `instrument.id` is a serial and starts at 1.

    That makes the failure land in the handler's own lookup, where the log names the
    instrument, rather than in validation, where it would name a field and be marked
    permanent. Which is the right split: a payload missing its subject is a bug in the
    enqueuer, not a malformed message.
    """
    assert Payload().instrument_id == 0


@pytest.mark.parametrize("years", [0, 21, -1])
def test_the_reach_is_bounded(years: int):
    """A backfill is tens of seconds of network per year across two providers. An
    unbounded `years` in a payload is an unbounded job, and the payload is the one place
    a caller can put a number the handler will act on."""
    with pytest.raises(pydantic.ValidationError):
        Payload(instrument_id=1, years=years)


def test_the_default_reach_matches_what_the_seeded_history_has():
    """Three years is what `scripts/backfill_daily_bars.py` takes by default and what
    Unit 19 loaded for the equities, so a created instrument arrives with the same depth
    as a seeded one -- which is what `risk_model`'s estimators are calibrated against."""
    assert DEFAULT_YEARS == 3
