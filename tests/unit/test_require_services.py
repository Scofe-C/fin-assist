"""`--require-services` turns an absent service from a skip into a failure.

The defence this guards is one line of policy, and it exists because a job that
declares a service and then skips past it reports green over a tier that never ran.
So the adversarial half matters more than the happy half: what has to be pinned is
that the *default* still skips -- `tests/unit` must be green on a machine with no
services at all, and a developer without compose up should not get a wall of red.

Tested against a stub config rather than through `pytest.Pytester`, because the
decision under test is one function and a nested pytest run would take seconds to
assert something a stub asserts exactly.
"""

from __future__ import annotations

import pytest

from tests.conftest import REQUIRE_SERVICES, missing_service, services_required


class _Config:
    """The two calls `missing_service` makes on a `pytest.Config`.

    `registered=False` reproduces an invocation whose initial conftest is not
    `tests/conftest.py`, where `pytest_addoption` never ran and the option does not
    exist. `getoption` would raise `ValueError` there; the caller passes a default
    so it does not, and this class is what makes that claim testable.
    """

    def __init__(self, *, strict: bool, registered: bool = True) -> None:
        self._strict = strict
        self._registered = registered

    def getoption(self, name: str, default: object = None) -> object:
        assert name == REQUIRE_SERVICES
        if not self._registered:
            return default
        return self._strict


def test_the_default_still_skips() -> None:
    """The load-bearing half. tests/unit runs with no Postgres and no Redis."""
    with pytest.raises(pytest.skip.Exception) as caught:
        missing_service(_Config(strict=False), "no Redis at redis://localhost:6379/0")
    assert "no Redis" in str(caught.value)


def test_the_flag_makes_an_absent_service_a_failure() -> None:
    """Both outcomes are caught and the type is asserted afterwards, and that shape
    is not tidiness -- it is the whole test.

    Written first as `pytest.raises(pytest.fail.Exception)`, it did not guard
    anything: a mutation removing the strict branch let `pytest.skip` fire inside the
    test body, which **skips this test** rather than failing it. So the guard went
    *quiet* when the defence was deleted -- a skipped check reading as a passing one,
    which is the defect this whole flag exists to stop, reproduced inside the test
    written to stop it. Catching `Skipped` too is what makes the mutation red.
    """
    with pytest.raises((pytest.fail.Exception, pytest.skip.Exception)) as caught:
        missing_service(_Config(strict=True), "no Redis at redis://localhost:6379/0")
    assert isinstance(caught.value, pytest.fail.Exception), (
        "an absent service under --require-services must fail, not skip"
    )
    # The message names the flag, because the reader of a red CI job did not
    # necessarily pass it and needs to know why absence stopped being tolerable.
    assert REQUIRE_SERVICES in str(caught.value)


def test_a_failure_is_not_a_skip_and_a_skip_is_not_a_failure() -> None:
    """`Skipped` and `Failed` are unrelated types, and the whole point is that the
    two outcomes cannot be confused. Asserted rather than assumed, because
    `pytest.skip` raising something `pytest.raises(pytest.fail.Exception)` also
    caught would make both tests above pass for the wrong reason."""
    assert not issubclass(pytest.skip.Exception, pytest.fail.Exception)
    assert not issubclass(pytest.fail.Exception, pytest.skip.Exception)


def test_an_unregistered_option_reads_as_lenient() -> None:
    """Defensive default, and it must fail *open* rather than closed: a run that
    could not register the option is a run whose author did not ask for strictness,
    and inventing it there would turn `pytest <some path>` red for a reason nothing
    on the command line explains."""
    assert services_required(_Config(strict=True, registered=False)) is False
    assert services_required(_Config(strict=True)) is True
