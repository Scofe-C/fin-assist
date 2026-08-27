"""Server-sent event framing. Pure string formatting, no FastAPI, no transport.

Hand-written rather than `sse-starlette`: the whole of the format this project uses is
three field names and a blank line, starlette already streams it, and a dependency here
would have to go in `[project].dependencies` rather than a group, because the image
builds with `--no-dev`.

**Three events.** `progress` is a step of the turn, `answer` arrives exactly once with
the whole verified reply, and `error` says the turn produced no publishable answer.
Nothing is streamed token by token, because `numeric_verify` checks a complete response
and prose rendered as it arrives puts an unverified figure in front of a reader.

**No `retry:` field.** It instructs `EventSource`, which only issues GET, and the chat
endpoint is a POST -- so a browser reads it with `fetch` and owns its own policy, which
should be to fetch the finished run by id rather than to re-run the turn.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

# Three event names, and the client is entitled to assume nothing else appears.
PROGRESS = "progress"
ANSWER = "answer"
ERROR = "error"

# A comment frame. Something has to cross the wire on a quiet stream or an
# intermediary will decide the connection is idle and close it, and a turn is
# quiet for as long as its slowest tool takes. A comment is the cheapest thing
# that is legal: the browser's parser skips it, so no client needs to know.
KEEPALIVE = ": keepalive\n\n"

# How long a stream may say nothing before a keepalive goes out. Seconds, as an
# int -- money is not the only reason to avoid a float here, but the no-float gate
# reads annotations too.
KEEPALIVE_SECONDS = 15

CONTENT_TYPE = "text/event-stream"


def format_event(event: str, data: Mapping[str, Any]) -> str:
    """One frame: an event name, its JSON body, and the blank line that ends it.

    `data:` is a per-line field, so a body with a raw newline needs one field per line,
    and getting that wrong loses everything after the first line while still producing a
    well-formed frame. The body is always one line because `json.dumps` escapes newlines
    -- a property of the encoder rather than of the values, so it holds for a model's
    prose as much as for a tool name. Taking a JSON body is part of the contract rather
    than a convenience, and a test asserts it.
    """
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {body}\n\n"
