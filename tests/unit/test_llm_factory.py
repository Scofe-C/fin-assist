"""Which provider answers, and the two tables that have to agree about models.

The point of this file is the pair of cross-table assertions below. `PRICING` says
what a model costs and `KNOWN_MODELS` says which provider can answer with it, and
neither table can see the other -- so a model added to one and forgotten in the
other is exactly the drift `ARCHITECTURE.md` section 8 exists to catch. Here it is
a failing test instead of a row in a document.
"""

from __future__ import annotations

import pytest

from app.agent.budget import PRICING, Usage, cost_of
from app.agent.llm.deepseek import DeepSeekClient
from app.agent.llm.factory import PROVIDERS, build_client, models_for
from app.agent.llm.gemini import GeminiClient
from app.settings import MissingSecretError, Settings


def settings(**overrides: object) -> Settings:
    """Settings from arguments only.

    `_env_file=None` is not tidiness: without it pydantic-settings reads the
    developer's `.env` locally and the source defaults in CI, so the same test
    asserts different things on different machines -- which `test_agent_budget` had
    to learn once already.
    """
    return Settings(
        database_url="postgresql:///x",
        redis_url="redis:///0",
        _env_file=None,
        **overrides,  # type: ignore[arg-type]
    )


# -- the two tables must agree --------------------------------------------------


@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_every_model_a_provider_knows_is_priced(provider: str):
    """A model this project cannot price is one it refuses to run, so a name in
    `KNOWN_MODELS` with no entry in `PRICING` is a chain that passes the factory
    and dies in `Budget` before the run opens."""
    unpriced = [m for m in PROVIDERS[provider].known_models if m not in PRICING]

    assert not unpriced, f"{provider} knows {unpriced}, which have no price"


def test_no_model_belongs_to_two_providers():
    """`PRICING` is keyed by model name alone and carries no provider, so the only
    thing saying who can answer with what is these sets. Overlapping them would
    make the chain check pass for the wrong client."""
    seen: dict[str, str] = {}
    for name, spec in PROVIDERS.items():
        for model in spec.known_models:
            assert model not in seen, f"{model} claimed by both {seen.get(model)} and {name}"
            seen[model] = name


@pytest.mark.parametrize("provider", sorted(PROVIDERS))
def test_every_default_chain_is_one_its_own_provider_accepts(provider: str):
    """Otherwise the zero-configuration path is the one path that fails."""
    assert models_for(provider) == PROVIDERS[provider].default_models


# -- what the factory refuses ---------------------------------------------------


def test_a_chain_left_pointing_at_the_previous_provider_is_refused_by_name():
    """The mistake this check exists for: LLM_PROVIDER changed and LLM_MODEL not.

    Without it the turn dies on its first request with a message naming a model,
    which sends a reader to look at the model rather than at the variable that is
    wrong.
    """
    with pytest.raises(ValueError) as exc:
        models_for("deepseek", ("gemini-3.7-flash",))

    assert "LLM_MODEL" in str(exc.value)
    assert "gemini-3.7-flash" in str(exc.value)


def test_a_typo_in_a_correctly_prefixed_model_is_refused_too():
    """The argument for a curated set over a `gemini-`/`deepseek-` prefix test.

    A prefix admits this, and the 2.5 family is the standing reminder that a name
    looking right is not the same as a model that answers.
    """
    with pytest.raises(ValueError, match="cannot answer with"):
        models_for("gemini", ("gemini-3.7-flashh",))


def test_a_fallback_from_the_wrong_provider_is_refused_even_with_a_valid_primary():
    """The half-configured chain is the quiet case: the turn works until the first
    rate limit, and then fails on the round that degraded."""
    with pytest.raises(ValueError, match="deepseek-v4-pro"):
        models_for("gemini", ("gemini-3.7-flash", "deepseek-v4-pro"))


def test_an_unknown_provider_names_the_ones_that_exist():
    with pytest.raises(ValueError, match=r"not one of \['deepseek', 'gemini'\]"):
        models_for("openai")


# -- building the client --------------------------------------------------------


def test_the_default_provider_answers_inside_the_chat_wall_budget():
    """This test used to pin the default to `gemini` so a deployment kept working. It
    fired when Unit 24 changed the default, which is exactly what it is for -- and the
    reason it was right to change is a measurement, so the assertion now carries the
    property rather than the name.

    Same client, same payload, same endpoint, "Say hi" with the five tool definitions
    attached: `gemini-3.7-flash` 43.74s (45.05 / 45.65 / 61.90 on repeats),
    `gemini-3.5-flash` 1.13s, `gemini-3.5-flash-lite` 0.66s, `deepseek-v4-flash` 0.94s.
    `PRESETS["chat"].max_wall_ms` is 45,000 and the loop now enforces it *mid-request*,
    so a default chain led by `gemini-3.7-flash` ends every chat turn as
    `budget_exceeded` instead of answering late. A default that cannot finish a turn is
    not a working deployment, which is the same thing the old test was protecting.

    Gemini is unchanged as a *configuration*: `LLM_PROVIDER=gemini` still resolves to its
    own three-model chain, and that is asserted below so the switch cannot quietly break
    the other provider.
    """
    assert settings().llm_provider == "deepseek"
    assert models_for(settings().llm_provider, settings().model_chain) == (
        "deepseek-v4-flash",
    )
    # The other provider's chain, still intact and still reachable -- but reordered in
    # Unit 25, because the same argument applies to it: its head is what
    # `LLM_PROVIDER=gemini` alone resolves to, and 43.74s cannot serve a 45,000ms
    # budget. `gemini-3.7-flash` is last now rather than absent, reached only when both
    # faster models return 429 or 5xx.
    assert models_for("gemini", ()) == (
        "gemini-3.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.7-flash",
    )


def test_every_default_chain_is_priced_so_a_switch_cannot_open_an_unpriced_run():
    """`Budget` prices the whole chain before the run opens, so a provider whose default
    chain has an unpriced entry fails at startup rather than after a 429. Asserted over
    both providers because the default moved between them in Unit 24, and a default is
    the one configuration nobody checks by hand."""
    for provider in ("gemini", "deepseek"):
        for model in models_for(provider, ()):
            cost_of(Usage(input_tokens=1), model)


def test_an_unset_model_means_the_providers_default_and_not_an_empty_chain():
    """`model_chain` returning `()` is a real answer -- "this deployment named no
    model" -- and the factory is what turns it into one."""
    assert settings(llm_provider="deepseek").model_chain == ()
    assert models_for("deepseek", ()) == ("deepseek-v4-flash",)


def test_fallbacks_are_ignored_when_no_primary_is_named():
    """A chain is a unit. Half a configured chain plus half a default one is a
    combination nobody chose -- and here it would also be a cross-provider one."""
    configured = settings(
        llm_provider="deepseek", llm_fallback_models="gemini-3.5-flash"
    ).model_chain

    assert configured == ()


def test_each_provider_requires_its_own_credential_by_name():
    """Two accounts, two keys. The error has to name the variable that is missing,
    which is the difference between a fixable message and a 401 three layers down.
    """
    with pytest.raises(MissingSecretError, match="DEEPSEEK_LLM_API_KEY"):
        build_client(settings(llm_provider="deepseek"))

    with pytest.raises(MissingSecretError, match="LLM_API_KEY"):
        build_client(settings(llm_provider="gemini"))


def test_the_configured_provider_is_the_one_built():
    deepseek = build_client(settings(llm_provider="deepseek", deepseek_llm_api_key="k"))
    gemini = build_client(settings(llm_provider="gemini", llm_api_key="k"))

    assert isinstance(deepseek, DeepSeekClient)
    assert isinstance(gemini, GeminiClient)
    assert deepseek.model == "deepseek-v4-flash"
    # The head of each provider's chain, which for Gemini is the fastest and not the
    # most capable -- see `DEFAULT_MODELS`.
    assert gemini.model == "gemini-3.5-flash"


def test_an_explicit_chain_is_honoured_rather_than_overridden():
    client = build_client(
        settings(
            llm_provider="deepseek",
            deepseek_llm_api_key="k",
            llm_model="deepseek-v4-pro",
        )
    )

    assert client.model == "deepseek-v4-pro"
    assert client.fallbacks == ()
