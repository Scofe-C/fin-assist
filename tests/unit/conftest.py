"""The unit tier answers to no configuration, and this is what makes that true.

`Settings(_env_file=None, ...)` reads no `.env` and still reads `os.environ`, so a
helper that looks isolated is not: with `WEB_UI_PORT=3100` exported,
`test_report_mail` asserted the 3000 default and failed, and with a real key exported
`test_llm_factory`'s missing-credential case stopped raising. Both are correct code
meeting a leaking environment, and both pass in a shell that happens to be empty --
which is the shape that gets discovered by somebody else.

The names come from `Settings.model_fields` rather than a list here, so a new setting
is covered without an edit. `TEST_DATABASE_URL` and its siblings are not settings
fields and survive, which is what `tests/conftest.py` reads.
"""

from __future__ import annotations

import os

import pytest

from app.settings import Settings, get_settings

# `case_sensitive=False` on Settings, so a field matches a variable of any casing.
_SETTING_NAMES = frozenset(name.upper() for name in Settings.model_fields)


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every variable `Settings` would read, for the duration of one test.

    `get_settings` is `lru_cache`d, so clearing the names is not enough on its own --
    a cached instance built before this fixture ran would answer from the environment
    it was built in.
    """
    for name in list(os.environ):
        if name.upper() in _SETTING_NAMES:
            monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
