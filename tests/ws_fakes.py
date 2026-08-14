"""A fake websocket, shared by the provider and adapter suites.

Injecting the connection is the reason stream_quotes takes `connect` as a
parameter: the behaviour worth testing is what happens when a socket closes,
stalls, or is refused, and all three are awkward to arrange against a real
endpoint and trivial against a fake.
"""

from __future__ import annotations

import asyncio

from websockets.exceptions import ConnectionClosed
from websockets.frames import Close


class FakeSocket:
    """Yields queued frames, then does whatever `then` says."""

    def __init__(self, frames: list[str], then: str = "close") -> None:
        self.frames = list(frames)
        self.then = then
        self.sent: list[str] = []

    async def send(self, frame: str) -> None:
        self.sent.append(frame)

    async def recv(self):
        if self.frames:
            return self.frames.pop(0)
        if self.then == "close":
            raise ConnectionClosed(Close(1000, "bye"), None)
        if self.then == "error":
            raise ConnectionError("peer went away")
        # "silent": a market with no trades. This is the case that hangs
        # shutdown if recv is awaited rather than raced.
        await asyncio.Event().wait()


class FakeConnect:
    """Hands out a fresh socket per connection, so reconnects are observable."""

    def __init__(
        self,
        socket: FakeSocket | None = None,
        raises: BaseException | None = None,
        sockets: list[FakeSocket] | None = None,
    ):
        self.queue = list(sockets) if sockets is not None else ([socket] if socket else [])
        self.raises = raises
        self.urls: list[str] = []
        self.opened: list[FakeSocket] = []

    def __call__(self, url: str):
        self.urls.append(url)
        return self

    async def __aenter__(self):
        if self.raises is not None:
            raise self.raises
        socket = self.queue.pop(0)
        self.opened.append(socket)
        return socket

    async def __aexit__(self, *exc) -> bool:
        return False
