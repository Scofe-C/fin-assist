"""The unit tier answers to no configuration, and this is what makes that true.

Every variable `Settings` would read is removed and no `.env` is read, through
`tests.hermetic.isolate_settings`. The two required URLs point at port 1 on loopback,
where nothing listens. A test that needs another value passes it explicitly.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from app.settings import get_settings
from tests.hermetic import isolate_settings

PLACEHOLDER_DATABASE_URL = "postgresql://unit:unit@127.0.0.1:1/unit_no_io"
PLACEHOLDER_REDIS_URL = "redis://127.0.0.1:1/0"


@pytest.fixture(autouse=True)
def _no_ambient_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    isolate_settings(
        monkeypatch,
        database_url=PLACEHOLDER_DATABASE_URL,
        redis_url=PLACEHOLDER_REDIS_URL,
    )
    yield
    get_settings.cache_clear()
