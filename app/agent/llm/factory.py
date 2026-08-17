"""Which provider answers this turn, and with which models.

One place, so that `deps.llm_client` and `scripts/try_agent_turn.py` cannot
disagree about how a provider is chosen -- they already had two copies of the
construction and a second provider would have made that two copies of a decision.

## What this refuses, and why it refuses it here

Switching provider is one variable, `LLM_PROVIDER`. The chain is optional and
defaults to the provider's own, because the failure this prevents is the obvious
one: `LLM_PROVIDER=deepseek` left beside a `LLM_MODEL` naming a Gemini model. That
combination is not a slow degradation, it is a turn that dies on its first
request, and the message it dies with names a model rather than the variable that
is wrong.

So a configured chain is checked against the provider's `KNOWN_MODELS` before
anything opens a socket, and the error names both variables. `settings.py` cannot
do this: it would have to know which models each provider has, which is the
client's business and changes when a model family is retired.

**`KNOWN_MODELS` is a curated set rather than a `gemini-`/`deepseek-` prefix
test.** A prefix passes a typo, and every model has to appear in `budget.PRICING`
anyway -- a model this project cannot price is one it refuses to run -- so
curating the list costs nothing that pricing did not already cost. What the sets
add on top of `PRICING` is the one fact pricing does not carry: which provider a
model belongs to. `tests/unit/test_llm_factory.py` asserts they stay priced and
stay disjoint, which is what keeps the two tables from drifting.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from app.agent.llm import deepseek, gemini
from app.agent.llm.base import LLMClient
from app.settings import Settings, get_settings


@dataclass(frozen=True, slots=True)
class Provider:
    """One provider, as everything outside its own module needs to see it.

    A record rather than four parallel dicts, so a provider added with a missing
    piece fails to construct here instead of at the one call site that reads that
    piece.
    """

    build: Callable[..., LLMClient]
    key_field: str
    known_models: frozenset[str]
    default_models: tuple[str, ...]


PROVIDERS: dict[str, Provider] = {
    "gemini": Provider(
        build=gemini.GeminiClient,
        key_field="llm_api_key",
        known_models=gemini.KNOWN_MODELS,
        default_models=gemini.DEFAULT_MODELS,
    ),
    "deepseek": Provider(
        build=deepseek.DeepSeekClient,
        key_field="deepseek_llm_api_key",
        known_models=deepseek.KNOWN_MODELS,
        default_models=deepseek.DEFAULT_MODELS,
    ),
}


def models_for(provider: str, configured: Sequence[str] = ()) -> tuple[str, ...]:
    """The chain this provider will use, checked against what it can answer with.

    Pure, and separate from `build_client`, so the refusal is testable without a
    key -- the whole point being that it happens before a credential is read or a
    socket is opened.
    """
    try:
        spec = PROVIDERS[provider]
    except KeyError:
        raise ValueError(
            f"LLM_PROVIDER={provider!r} is not one of {sorted(PROVIDERS)}"
        ) from None

    chain = tuple(configured) or spec.default_models
    foreign = [model for model in chain if model not in spec.known_models]
    if foreign:
        raise ValueError(
            f"LLM_PROVIDER={provider!r} cannot answer with {foreign}; it knows "
            f"{sorted(spec.known_models)}. Fix LLM_MODEL and LLM_FALLBACK_MODELS, "
            "or unset both to use this provider's default chain"
        )
    return chain


def build_client(settings: Settings | None = None) -> LLMClient:
    """The provider client for one turn.

    `require_secret` raises naming the environment variable, which is the
    difference between "DEEPSEEK_LLM_API_KEY is missing" and a 401 from the
    provider three layers down.
    """
    settings = settings or get_settings()
    spec = PROVIDERS[settings.llm_provider]
    models = models_for(settings.llm_provider, settings.model_chain)
    return spec.build(settings.require_secret(spec.key_field), models=models)
