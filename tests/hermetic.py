"""Shut every source `Settings` reads, for one test, and name the two required URLs.

`Settings` reads `os.environ` and a `.env` in the working directory. A test tier that
closes only the first still passes on any machine with a `.env` and fails on a clean
checkout, which is what CI is.
"""

from __future__ import annotations

import os

import pytest

from app.settings import Settings, get_settings

# `case_sensitive=False` on Settings, so a field matches a variable of any casing.
SETTING_NAMES = frozenset(name.upper() for name in Settings.model_fields)


def isolate_settings(monkeypatch: pytest.MonkeyPatch, *, database_url: str, redis_url: str) -> None:
    """Remove every settings variable, stop `.env` being read, then set the two URLs.

    The names come from `Settings.model_fields`, so a new setting is covered without an
    edit; `TEST_DATABASE_URL` and its siblings are not fields and survive. The cache is
    cleared because `get_settings` is `lru_cache`d, and the caller clears it again after.
    """
    for name in list(os.environ):
        if name.upper() in SETTING_NAMES:
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("REDIS_URL", redis_url)
    get_settings.cache_clear()
