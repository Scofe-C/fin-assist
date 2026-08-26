"""Which provider answers this turn, and with which models.

One place, so that `deps.llm_client` and `scripts/try_agent_turn.py` cannot
disagree about how a provider is chosen -- they already had two copies of the
construction and a second provider would have made that two copies of a decision.

## Two layers of decision, and the trigger is the outer one

`TRIGGER_PROVIDERS` says who answers a *kind* of turn when nothing is configured;
`LLM_PROVIDER` and `LLM_MODEL` override it for every kind. `resolve` is the whole
precedence and it is pure, so the decision is assertable with no key and no socket.

The trigger is the axis because in this codebase it already *is* the kind of the
question -- it reaches both drivers, `scripts/try_agent_turn.py` takes it as a flag,
and `budget.PRESETS` is a table keyed on it. Classifying the question text instead
was rejected twice over: a keyword table is the general-purpose evaluator this
project refuses, and a model call to decide which model to call doubles the latency
the table exists to cut.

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

from app.agent.llm import deepseek, gemini, ollama
from app.agent.llm.base import LLMClient
from app.settings import Settings, get_settings


@dataclass(frozen=True, slots=True)
class Provider:
    """One provider, as everything outside its own module needs to see it.

    A record rather than four parallel dicts, so a provider added with a missing
    piece fails to construct here instead of at the one call site that reads that
    piece.

    `key_field` is optional since Unit 48, and `None` is a real answer rather than
    a gap: a model running on this machine has no credential to check. It is not
    an empty string, because `require_secret` exists precisely to refuse one -- so
    a keyless provider written that way would fail at startup naming a variable
    nobody is meant to set.

    `settings_field` is how a provider says which setting stands in for the key.
    Ollama needs an address rather than a secret, and putting it here keeps
    `build_client` a single expression instead of a branch per provider.
    """

    build: Callable[..., LLMClient]
    known_models: frozenset[str]
    default_models: tuple[str, ...]
    key_field: str | None = None
    settings_field: str | None = None
    # Anything else this provider's constructor needs, read off `Settings`. Empty
    # for the two that need nothing, which is why it is a mapping of names rather
    # than a second positional argument nobody else has.
    options: tuple[tuple[str, str], ...] = ()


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
    # The local one. No `key_field`: the model runs on this machine, so there is
    # no credential to require and nothing to leak. What it needs instead is an
    # address and a context window, both of which vary per machine rather than per
    # account.
    "ollama": Provider(
        build=ollama.OllamaClient,
        settings_field="ollama_base_url",
        options=(("num_ctx", "ollama_num_ctx"),),
        known_models=ollama.KNOWN_MODELS,
        default_models=ollama.DEFAULT_MODELS,
    ),
}


# Which provider answers each kind of turn, when a deployment names none.
#
# Keyed on `trigger` because in this codebase that *is* the kind of the question:
# it already reaches both drivers, `scripts/try_agent_turn.py` already takes
# `--trigger`, and `budget.PRESETS` is already a table keyed on it. This is a second
# dimension on an existing key rather than a new mechanism, which is what keeps it
# clear of the rule against speculative abstraction.
#
# Total over `agent_run.trigger`'s CHECK, for the reason `PRESETS` gives about
# itself: four values are allowed, all four are here, so no trigger can arrive
# without an answer. `None` is one of the answers, not a gap.
#
# The assignment is measured, on one real three-tool risk question rather than on a
# smoke test:
#
#   deepseek-v4-flash   115.0s          16,824 output tokens
#   gemini-3.5-flash    8.9s and 21.9s  1,565-3,825 output tokens
#
# Not verbosity -- the answers are 2.6-3.6k characters either way -- but reasoning
# content, which was about seven eighths of one DeepSeek round's output budget. So
# `chat` gets the model that answers while somebody waits, and `report`, with a
# 180,000ms budget and nobody waiting, gets the one whose thinking is worth its time.
#
# `eval` is deliberately `None`. An evaluation whose model can move measures a
# different thing from the one it was recorded against, which is exactly why
# `PRESETS["eval"]` carries `max_compactions=0`; so an eval names its provider or it
# is refused. A default here would be a silent change to the comparison.
#
# `alert_enrich` gets gemini, and the measurement above is the whole argument: its
# budget is 15,000ms, so a provider averaging 115s cannot finish inside it even
# once. Reaching for the better reasoner here would produce a job that times out
# every single time and a feature that never worked -- and because the paragraph
# is omissible, it would fail silently.
TRIGGER_PROVIDERS: dict[str, str | None] = {
    "chat": "gemini",
    "report": "deepseek",
    "alert_enrich": "gemini",
    "eval": None,
}

# The one user whose data may reach a model, and the reason it is a constant.
#
# `ARCHITECTURE.md` section 6: no real portfolio goes to a model tier that may
# train on it. Every provider configured today is a development surface, and the
# invariant was structural for as long as every driver read a user id off an HTTP
# request and pinned it to the seeded user -- `scripts/try_agent_turn.py`
# hard-codes it rather than accepting one.
#
# Drivers nobody asked for break that structure, because they read their subject
# off data instead. `enrich_alert_narrative` was the first: it takes the user from
# the alert that fired, and a notification body -- a symbol, a price, a drawdown --
# is a portfolio described just as much as a tool result is. The report narrative
# is the second and it is far worse, because a report's figures table **is** the
# portfolio: value, flows, every holding's weight and return, what opened and what
# closed.
#
# So the parameter is refused rather than trusted, and the check runs **before the
# client is built** at every call site. It lives here, beside `TRIGGER_PROVIDERS`,
# because this module is the other half of "who gets to talk to a model" and
# because every driver must already import it to obtain a client -- a third copy
# in a third handler is the shape this was promoted to prevent.
#
# This is the single line to relax when a provider commits in writing not to train
# on its inputs and not to have them read by humans. "Is the key paid" is not that
# question: Unit 10 disproved it on a topped-up DeepSeek key.
MODEL_SAFE_USER = 1


def may_reach_model(user_id: int) -> bool:
    """Whether this user's data may be sent to a model at all.

    A function rather than a bare `==` at three call sites, so the rule has one
    name a grep finds and one place a future allowlist would go.
    """
    return user_id == MODEL_SAFE_USER


def resolve(trigger: str, settings: Settings) -> tuple[str, tuple[str, ...]]:
    """Which provider answers this turn, and with which chain.

    Pure, and separate from `build_client` for the same reason `models_for` is: the
    whole decision has to be assertable without a credential and without a socket.

    **Explicit configuration wins, for every trigger.** That is what makes "keep both
    providers" cost nothing -- `LLM_PROVIDER=deepseek` still puts DeepSeek on a chat
    turn, and it is the path the measurement above was taken through.
    """
    if settings.llm_provider:
        return settings.llm_provider, models_for(settings.llm_provider, settings.model_chain)

    if settings.llm_model:
        # A chain is a unit. `model_chain` already refuses to combine a configured
        # primary with default fallbacks for that reason; with a trigger table, a bare
        # `LLM_MODEL` is additionally ambiguous about *whose* model it is -- the two
        # providers share no model name, but nothing here should be guessing from one.
        raise ValueError(
            f"LLM_MODEL={settings.llm_model!r} names a model but LLM_PROVIDER is "
            "unset, so nothing says which provider it belongs to. Set both, or unset "
            "LLM_MODEL to let the trigger choose"
        )

    try:
        provider = TRIGGER_PROVIDERS[trigger]
    except KeyError:
        raise ValueError(
            f"trigger {trigger!r} is not one of {sorted(TRIGGER_PROVIDERS)}"
        ) from None

    if provider is None:
        raise ValueError(
            f"trigger {trigger!r} has no default provider on purpose: an evaluation "
            "whose model can move is not comparable with the run it is measured "
            "against. Set LLM_PROVIDER, and LLM_MODEL to pin the chain"
        )

    return provider, models_for(provider)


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


def build_client(settings: Settings | None = None, *, trigger: str) -> LLMClient:
    """The provider client for one turn.

    `trigger` is required rather than defaulted. A caller that does not know which
    kind of turn it is running cannot choose a model for it, and a default of `chat`
    here would let the report driver quietly inherit chat's provider -- which is the
    drift the table exists to prevent.

    `require_secret` raises naming the environment variable, which is the
    difference between "DEEPSEEK_LLM_API_KEY is missing" and a 401 from the
    provider three layers down.
    """
    settings = settings or get_settings()
    provider, models = resolve(trigger, settings)
    spec = PROVIDERS[provider]
    if spec.key_field is not None:
        first = settings.require_secret(spec.key_field)
    elif spec.settings_field is not None:
        # Not `require_secret`: this is an address, it has a working default, and
        # an empty one is refused by the client's own constructor naming the
        # variable. Routing it through the secret gate would report a missing
        # secret for a provider that has none.
        first = str(getattr(settings, spec.settings_field))
    else:
        raise ValueError(f"provider {provider!r} declares neither a key nor a setting")
    extra = {name: getattr(settings, field) for name, field in spec.options}
    return spec.build(first, models=models, **extra)
