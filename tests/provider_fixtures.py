"""Reading recorded provider responses, shared by the decoder tests.

Same shape as tests/ordering_cases.py: one loader, so that the header
convention is defined once rather than reimplemented per provider.

Two formats, because two transports. A websocket recording is a header line
followed by one frame per line; a REST recording is one JSON object holding the
request, the status and the body.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal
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


@dataclass(frozen=True, slots=True)
class RestRecording:
    provider: str
    status: int
    payload: object
    header: dict


def load_rest(provider: str, name: str) -> RestRecording:
    """One captured REST response.

    Parsed with parse_float=Decimal, exactly as providers.base.load_frame does,
    so a test can never see a float the production path would not have made.
    """
    path = FIXTURE_ROOT / provider / f"{name}.json"
    envelope = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    if "_fixture" not in envelope:
        raise AssertionError(f"{path}: not a fixture envelope")
    return RestRecording(
        provider=envelope.get("provider", provider),
        status=int(envelope["http_status"]),
        payload=envelope["response"],
        header=envelope,
    )
