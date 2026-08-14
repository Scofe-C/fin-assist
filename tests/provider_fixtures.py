"""Reading recorded provider frames, shared by the decoder tests.

Same shape as tests/ordering_cases.py: one loader, so that the header
convention is defined once rather than reimplemented per provider. The header
is line one and every following line is a frame exactly as it arrived.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_ROOT = REPO_ROOT / "fixtures" / "providers"


@dataclass(frozen=True, slots=True)
class Recording:
    provider: str
    frames: list[str]
    provisional: bool
    header: dict

    @property
    def path_note(self) -> str:
        return f"{self.provider} ({'provisional' if self.provisional else 'captured'})"


def load(provider: str, name: str = "trades.jsonl") -> Recording:
    path = FIXTURE_ROOT / provider / name
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        raise AssertionError(f"{path} is empty")

    header = json.loads(lines[0])
    if "_fixture" not in header:
        raise AssertionError(f"{path}: first line is not a fixture header")

    frames = [line for line in lines[1:] if line.strip()]
    if not frames:
        raise AssertionError(f"{path}: header but no frames")

    return Recording(
        provider=header.get("provider", provider),
        frames=frames,
        provisional=bool(header.get("provisional", False)),
        header=header,
    )
