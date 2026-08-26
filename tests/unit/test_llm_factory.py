"""Which provider answers, and the two tables that have to agree about models.

The point of this file is the pair of cross-table assertions below. `PRICING` says
what a model costs and `KNOWN_MODELS` says which provider can answer with it, and
neither table can see the other -- so a model added to one and forgotten in the
other is exactly the drift `ARCHITECTURE.md` section 8 exists to catch. Here it is
a failing test instead of a row in a document.
"""

from __future__ import annotations

import pytest

from app.agent.budget import PRESETS, PRICING, Usage, cost_of
from app.agent.llm.deepseek import DeepSeekClient
from app.agent.llm.factory import (
    PROVIDERS,
    TRIGGER_PROVIDERS,
    build_client,
    models_for,
    resolve,
)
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
    """Every registered provider, derived rather than listed.

    The refusal's whole value is that it tells a reader what to type instead, so the
    assertion is that it names them **all** -- which stays true as providers are added
    and fails if one is ever registered without reaching the message. Spelling the list
    out here made adding the third provider edit a test that was not about it.
    """
    with pytest.raises(ValueError) as refused:
        models_for("openai")
    for name in PROVIDERS:
        assert name in str(refused.value)
    assert str(sorted(PROVIDERS)) in str(refused.value)


# -- building the client --------------------------------------------------------


def test_every_trigger_has_both_a_budget_and_a_provider():
    """The real drift guard, and the reason the table is keyed on `trigger` at all.

    `agent_run.trigger` has a CHECK for exactly three values, so both tables are total
    by construction -- and a new trigger needs a budget *and* a provider. Nothing else
    can say that: `PRESETS` cannot see this module and this module prices nothing.
    Asserted as a set equality rather than two length checks, because a trigger present
    in one and misspelled in the other is the failure.
    """
    assert set(TRIGGER_PROVIDERS) == set(PRESETS)


def test_the_chat_trigger_does_not_lead_with_the_model_that_cannot_finish_a_turn():
    """This test used to pin the default to a provider name. It has fired twice now,
    which is what it is for, and both times the name was the wrong thing to assert --
    so it asserts the property instead.

    The property: whichever model answers a chat turn first has to be able to finish
    one. `PRESETS["chat"].max_wall_ms` is 45,000 and the loop has enforced it
    *mid-request* since Unit 24, so a slow head does not answer late, it ends the turn
    `budget_exceeded`. `gemini-3.7-flash` measured 43.74s (45.05 / 45.65 / 61.90 on
    repeats) and is therefore not admissible at the head.

    And the measurement that decides between providers is a turn, not a smoke test. On
    one real three-tool risk question: `deepseek-v4-flash` 115.0s for 16,824 output
    tokens, `gemini-3.5-flash` 8.9s and 21.9s for 1,565-3,825. That is why `chat`
    resolves to Gemini rather than to the provider Unit 24 chose from "Say hi" alone.
    """
    provider, chain = resolve("chat", settings())

    assert provider == "gemini"
    assert chain[0] == "gemini-3.5-flash"
    # Still reachable and still priced, just not first -- the fallback triggers on 429
    # and 5xx, where a slow answer beats none.
    assert "gemini-3.7-flash" in chain


def test_the_report_trigger_takes_the_slower_reasoning_provider_on_purpose():
    """Not a leftover from the old default. `PRESETS["report"]` allows 180,000ms and
    nobody waits on a job, so the reasoning content that makes DeepSeek unusable for
    chat is affordable here: the measured report turn spent 19,489 output tokens over
    137s for $0.031, against a $0.20 cap.

    That run also read **22,144 cached** input tokens, which is the part worth stating
    carefully. It is evidence about *this* path, not a general claim that DeepSeek is
    cheaper per token -- the Gemini chat turns measured beside it read 0 and 2,012
    cached, and one of them cost $0.069. Whether Gemini's implicit cache is simply
    intermittent or is being read wrong is `gemini.py`'s own open question, so no cost
    ranking is asserted here.
    """
    provider, chain = resolve("report", settings())

    assert (provider, chain) == ("deepseek", ("deepseek-v4-flash",))


def test_an_eval_must_pin_its_own_provider_rather_than_inherit_one():
    """`None` in the table is an answer, not a gap.

    An evaluation whose model can move is not comparable with the run it is measured
    against, which is the same reason `PRESETS["eval"]` carries `max_compactions=0`. A
    default here would change a comparison silently, so the refusal names the variable
    and the reason.
    """
    with pytest.raises(ValueError) as exc:
        resolve("eval", settings())

    assert "LLM_PROVIDER" in str(exc.value)
    assert "comparable" in str(exc.value)


def test_a_model_with_no_provider_is_refused_naming_both_variables():
    """A chain is a unit -- the argument `model_chain` already makes by ignoring
    fallbacks with no primary. With a trigger table there is a second reason: nothing
    says which provider a bare `LLM_MODEL` belongs to, and guessing from the name is
    exactly what `KNOWN_MODELS` exists instead of."""
    with pytest.raises(ValueError) as exc:
        resolve("chat", settings(llm_model="gemini-3.5-flash"))

    assert "LLM_MODEL" in str(exc.value)
    assert "LLM_PROVIDER" in str(exc.value)


def test_an_explicit_provider_wins_over_the_trigger_default():
    """Keeping both providers usable is this line. A deployment that names one gets it
    on every trigger, which is how the comparison in these docstrings was measured."""
    provider, chain = resolve("chat", settings(llm_provider="deepseek"))

    assert (provider, chain) == ("deepseek", ("deepseek-v4-flash",))


def test_an_unknown_trigger_names_the_ones_that_exist():
    """The list is derived, not spelled. Pinning it meant every added trigger
    failed this test with a message that was already correct, which trains the
    reader to update the assertion without reading it."""
    with pytest.raises(ValueError) as caught:
        resolve("summarise", settings())

    assert str(sorted(TRIGGER_PROVIDERS)) in str(caught.value)


def test_every_triggers_chain_is_priced_so_no_trigger_can_open_an_unpriced_run():
    """`Budget.__init__` prices `(model, *fallbacks)` before the run opens, so an
    unpriced entry is a startup failure rather than a surprise after a 429.

    Over every trigger and not merely every provider: the two tables can now disagree
    in a new way -- a trigger pointing at a provider whose chain gained an unpriced
    model -- and a default is the one configuration nobody checks by hand."""
    for trigger, provider in TRIGGER_PROVIDERS.items():
        if provider is None:
            continue
        _provider, chain = resolve(trigger, settings())
        assert chain, trigger
        for model in chain:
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
        build_client(settings(llm_provider="deepseek"), trigger="chat")

    with pytest.raises(MissingSecretError, match="LLM_API_KEY"):
        build_client(settings(llm_provider="gemini"), trigger="chat")


def test_the_configured_provider_is_the_one_built():
    deepseek = build_client(
        settings(llm_provider="deepseek", deepseek_llm_api_key="k"), trigger="chat"
    )
    gemini = build_client(settings(llm_provider="gemini", llm_api_key="k"), trigger="chat")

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
        ),
        trigger="chat",
    )

    assert client.model == "deepseek-v4-pro"
    assert client.fallbacks == ()
