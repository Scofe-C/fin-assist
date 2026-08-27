"""Request-scoped dependencies: the internal token, and the model client.

The shape is browser -> Next.js (cookie) -> FastAPI (token), and the token is the half
that keeps FastAPI from growing its own cookie, CORS and CSRF story.

**An unconfigured token refuses every caller.** `compare_digest("", "")` is True, so a
deployment that forgot the variable would allow everyone -- silently, and looking
exactly like a deployment that got it right.

**The model client is a dependency**, so a test can override it with `ReplayLLMClient`
and drive the endpoint through regime A with no network and no key. Constructed per
request rather than shared, because the client accumulates a per-turn trace and a
per-turn fallback position, and sharing one would blend two runs into one recording.
"""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, status

from app.agent.llm.base import LLMClient
from app.agent.llm.factory import build_client
from app.settings import get_settings

TOKEN_HEADER = "X-Internal-Token"


async def require_internal_token(
    x_internal_token: str | None = Header(default=None, alias=TOKEN_HEADER),
) -> None:
    """Refuse anything that does not present the configured shared secret."""
    expected = get_settings().internal_api_token
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                "INTERNAL_API_TOKEN is not configured, so no caller can be "
                "authenticated; set it on the API and on the BFF"
            ),
        )
    if not x_internal_token or not secrets.compare_digest(x_internal_token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"a valid {TOKEN_HEADER} header is required",
        )


def llm_client() -> LLMClient:
    """The provider client for one turn, whichever provider is configured.

    Which one, and with which models, is `agent.llm.factory`'s decision -- and it
    is there rather than here so that this endpoint and `scripts/try_agent_turn.py`
    cannot disagree about it. Both used to construct the client themselves, which
    was two copies of a one-line decision and would have become two copies of a
    real one.

    `trigger="chat"` is not a default being restated: `/v1/chat` is statically the
    chat trigger, and a FastAPI dependency takes no arguments so there is nothing
    else it could be. When the report driver arrives it passes its own, which is why
    `build_client` refuses to assume.
    """
    return build_client(trigger="chat")
