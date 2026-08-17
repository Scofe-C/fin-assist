"""Request-scoped dependencies: the internal token, and the model client.

## The token

`INTERNAL_API_TOKEN` has been in `.env.example` since Unit 1 and had no receiver:
the BFF was documented as sending a header that nothing checked. Block 06's shape is
browser -> Next.js (cookie) -> FastAPI (token), and the token is the half that keeps
FastAPI from having to grow its own cookie, CORS and CSRF story.

**An unconfigured token refuses every caller.** `compare_digest("", "")` is True, so
a deployment that forgot the variable would allow everyone -- silently, and looking
exactly like a deployment that got it right. Failing loud when a secret is missing is
what `settings.require_secret` already does everywhere else.

## The model client

A dependency, so a test can override it with `ReplayLLMClient` and drive the endpoint
through regime A with no network and no key. Constructed per request rather than
shared: the client accumulates a per-turn trace and a per-turn fallback position, and
sharing one across turns would blend two runs into one recording.
"""

from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, status

from app.agent.llm.base import LLMClient
from app.agent.llm.gemini import GeminiClient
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
    """The provider client for one turn.

    `require_secret` raises naming the environment variable, which is the difference
    between "LLM_API_KEY is missing" and a 400 from the provider three layers down.
    """
    settings = get_settings()
    return GeminiClient(
        settings.require_secret("llm_api_key"), models=settings.model_chain
    )
