"""Server-sent event framing. Pure string formatting, no FastAPI, no transport.

Hand-written rather than `sse-starlette`, for the same reason `/metrics` is
hand-written rather than importing `prometheus_client`: the whole of the format
that this project uses is three field names and a blank line, and starlette --
already present through FastAPI -- streams it. A dependency here would also have
to go in `[project].dependencies` and never a group, because the image builds with
`--no-dev`; that is the `httpx` lesson from Unit 6e, and it is a lesson about the
cost of a dependency, not just about where to declare one.

## The three events

`progress` is a step of the turn. `answer` arrives exactly once and carries the
whole verified reply. `error` says the turn did not produce a publishable answer
and why.

There is no `answer` streamed token by token, and that is a consequence rather than
a preference: `numeric_verify` checks a complete response, so prose rendered as it
arrives would put an unverified figure in front of a reader and leave nothing to do
about it but strike it through afterwards. The process streams instead, which is
the reproducibility work made visible.

## Why there is no `retry:` field

`retry` instructs `EventSource` how long to wait before reconnecting, and
`EventSource` only issues GET. The chat endpoint is a POST, so a browser reads it
with `fetch` and a `ReadableStream` and owns its own retry policy -- and the right
policy is not to re-run the turn but to fetch the finished run by id.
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

    `data:` is a per-line field. A body containing a raw newline would need one
    field per line, and getting that wrong loses everything after the first line
    while still producing a well-formed frame -- the quietest possible bug on this
    wire. The body is always a single line here because `json.dumps` escapes
    newlines and carriage returns, which is a property of the encoder rather than
    of the values, so it holds for a model's prose as much as for a tool name. A
    test asserts it directly; taking a JSON body is therefore part of this
    function's contract, not a convenience.
    """
    body = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event}\ndata: {body}\n\n"
