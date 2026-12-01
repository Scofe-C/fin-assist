"""The unit tier answers to no configuration, and this is what makes that true.

Two sources feed `Settings`, and both are shut per test: every variable it would read
is removed from `os.environ`, and `model_config["env_file"]` is set to None so no
`.env` is read either. With only the first, a developer's `.env` supplied
`DATABASE_URL` and `REDIS_URL`, eighteen tests passed on every machine that had one,
and failed in CI, which has none.

The two required URLs are then set to placeholders that point at port 1 on loopback,
where nothing listens. A test that needs another value passes it explicitly.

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

PLACEHOLDER_DATABASE_URL = "postgresql://unit:unit@127.0.0.1:1/unit_no_io"
PLACEHOLDER_REDIS_URL = "redis://127.0.0.1:1/0"


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every variable and dotenv file `Settings` would read, for one test.

    `get_settings` is `lru_cache`d, so clearing the names is not enough on its own --
    a cached instance built before this fixture ran would answer from the environment
    it was built in.
    """
    for name in list(os.environ):
        if name.upper() in _SETTING_NAMES:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("DATABASE_URL", PLACEHOLDER_DATABASE_URL)
    monkeypatch.setenv("REDIS_URL", PLACEHOLDER_REDIS_URL)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()
