"""Process configuration. Missing required values fail at startup, by name.

Two tiers of "required":

  required at boot   DATABASE_URL / REDIS_URL. No role can run without them, so
                     their absence blows up the instant the process starts.

  required at use    provider keys, SMTP credentials, LLM key. Only the paths that
                     call out need them, so they fail in require_secret() naming the
                     same env var -- otherwise compose cannot come up without fake
                     keys, which trains people to ignore the check.

See docs/technical/operations.md and .env.example.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MissingSecretError(RuntimeError):
    """A secret was used but never configured.

    The message must name the env var; without it this is expensive to trace.
    """


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # -- required at boot --
    database_url: str
    redis_url: str

    # -- required at use (default empty, require_secret() is the gate) --
    finnhub_api_key: str = ""
    alpaca_key_id: str = ""
    alpaca_secret_key: str = ""
    # One key per provider, because they are separate credentials from separate
    # accounts and a single LLM_API_KEY would have to be re-pasted to switch.
    # `agent.llm.factory` decides which one is required, so an unset key still
    # fails by name.
    llm_api_key: str = ""
    deepseek_llm_api_key: str = ""
    # Declared and read by nothing, deliberately: it belongs to a browser cookie
    # session that does not exist yet, and the only authentication surface today is
    # the internal token below. Named here so a reader does not go looking for the
    # caller, and kept because removing a variable a deployment may already have set
    # is a bigger decision than leaving one unread.
    session_secret: str = ""
    internal_api_token: str = ""

    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "fin-assist@localhost"

    # Which host port compose publishes the web UI on. Declared here purely so
    # that `public_base_url` below can default to something that works, and it is
    # the same variable compose already interpolates -- one place says which port,
    # rather than two that can disagree.
    web_ui_port: int = 3000

    # Where a link in an outgoing mail points. Not a URL any process here fetches:
    # it is what a *recipient* pastes into a browser, so it has to be the published
    # address, and inside compose the UI is `web-ui:3000` for nobody outside.
    #
    # Empty means "derive it", the `llm_provider` convention. A literal default here
    # is what put a link to a port nothing listens on into every report mail on a box
    # that had moved `WEB_UI_PORT` -- and nothing failed, because only clicking it
    # would have said so.
    public_base_url: str = ""

    # -- the model --
    # Which provider answers, for every kind of turn. Empty is the normal setting and
    # means "the trigger decides": `agent.llm.factory.TRIGGER_PROVIDERS` holds that,
    # because it needs to know which models each provider has.
    #
    # A named provider here is honoured and wins on every trigger. There is
    # deliberately no hard default, because ranking two providers needs a real turn
    # rather than a smoke test -- see `dependencies.md`, "Which provider answers, and
    # for which trigger". Every provider configured today is a development and demo
    # surface; ARCHITECTURE.md's product boundaries say why paying is not the axis.
    llm_provider: Literal["", "gemini", "deepseek", "ollama"] = ""
    # Empty means "whatever this provider ships as its default chain", so switching
    # provider is one variable rather than three. A named model is checked against the
    # provider, so a chain left pointing at the previous one fails at startup rather
    # than on the first request.
    #
    # `thinking_level` and `max_output_tokens` are constants in the client instead:
    # nothing varies them per deployment, and both reach `agent_run.model_params`
    # either way.
    llm_model: str = ""
    # Tried in order when the one before is rate limited. A comma-separated
    # string rather than a list because pydantic-settings wants JSON for a
    # complex type, and `LLM_FALLBACK_MODELS=["a","b"]` in a .env file is a
    # thing people get wrong once each.
    llm_fallback_models: str = ""

    # Where a local Ollama is listening. Not behind `require_secret`, because a local
    # model has no credential -- which is what makes it a third provider rather than a
    # third key.
    #
    # A setting rather than a constant because the address differs per process: from a
    # shell the server is on `localhost`, and from inside a container it is on the
    # host, which on Docker Desktop is `host.docker.internal`. `compose.dev.yml` sets
    # that; this default is the one a shell wants.
    ollama_base_url: str = "http://localhost:11434"
    # The context window every request asks for, and the ceiling the client refuses a
    # truncated answer against.
    #
    # A setting rather than a constant, unlike `max_output_tokens`, because the KV
    # cache is VRAM and this is the one knob a different card changes. The measured
    # table, and why leaving it to the server's own default silently cuts a prompt
    # this build considers well within budget, are in `app/agent/llm/ollama.py`.
    ollama_num_ctx: int = 16_384

    # -- optional --
    marketaux_api_key: str = ""
    alphavantage_api_key: str = ""

    # -- runtime knobs, not secrets --
    # The evaluation cadence is a pure performance dial: the FSM compares
    # timestamps, not counters, so changing it does not change alert semantics.
    evaluate_interval_seconds: int = Field(default=60, ge=10, le=600)
    heartbeat_interval_seconds: int = Field(default=10, ge=1, le=120)
    # How many heartbeat periods the probe tolerates. Three leaves room for a
    # GC pause without flapping.
    heartbeat_stale_factor: int = Field(default=3, ge=2, le=10)

    # -- streamer --
    # Default 'none': the streamer runs with no feed rather than failing to start, so
    # every other service can be brought up before a provider exists.
    #
    # These name the feed, not the stored provenance. STREAM_SOURCE=finnhub runs a
    # provider whose name -- and so whose instrument_alias.src and Tick.src -- is
    # finnhub_ws, because a finnhub_rest path against the same instruments follows.
    stream_source: Literal["none", "replay", "finnhub", "binance"] = "none"
    stream_replay_path: str = ""
    # 'once' keeps the recorded timestamps and stops at the end of the file;
    # 'live' shifts the recording onto now, paces it, and loops. See
    # services.stream_sources.ReplayTickSource.
    stream_replay_mode: Literal["once", "live"] = "once"
    # How long a source that promises continuity may stay silent before the
    # probe calls it unhealthy. Block 01's example figure.
    stream_tick_max_age_seconds: int = Field(default=90, ge=10, le=3600)
    # Bars are written when their minute is over, so this only decides how
    # soon after the boundary that happens.
    stream_flush_interval_seconds: int = Field(default=5, ge=1, le=60)
    # Which streamer instances this deployment runs, read by **web-api only** and by
    # nothing that streams: a streamer knows which one it is from its own
    # STREAM_SOURCE, while /metrics has to enumerate processes it is not.
    #
    # A **declaration, not an observation**. Scanning `hb:streamer*` would make the
    # label set a function of live Redis state, so a dead instance whose TTL expired
    # would vanish from the metric -- and nothing could pin the label set against
    # compose, which is what the test comparing this default to compose.dev.yml does.
    #
    # Comma-separated for `model_chain`'s reason: pydantic-settings wants JSON for a
    # complex type, and STREAM_INSTANCES=["a","b"] in a .env is a thing people get
    # wrong once each.
    stream_instances: str = "binance,finnhub"

    @property
    def model_chain(self) -> tuple[str, ...]:
        """The configured chain, or empty when nothing was configured.

        One list rather than two settings, because every caller wants the whole chain:
        the client walks it on a rate limit, `Budget` prices every entry, and
        `model_params` records it. Empty is a real answer -- `agent.llm.factory`
        substitutes the provider's default. Fallbacks are ignored when no primary is
        named, because half a configured chain plus half a default one is a
        combination nobody chose.
        """
        if not self.llm_model:
            return ()
        rest = [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]
        return (self.llm_model, *rest)

    @property
    def declared_streamers(self) -> tuple[str, ...]:
        """The streamer instances /metrics should enumerate.

        Empty is a real answer -- no streamer exports no series, which is not the same
        as exporting zeros -- and also the one thing this cannot tell from a
        misconfiguration, so the default is populated and a test pins it to compose.
        """
        return tuple(name.strip() for name in self.stream_instances.split(",") if name.strip())

    def require_secret(self, field: str) -> str:
        value = getattr(self, field)
        if not value:
            raise MissingSecretError(
                f"environment variable {field.upper()} is not set; see .env.example"
            )
        return value


def report_base_url(settings: Settings) -> str:
    """The base URL a mail's recipient clicks, resolved.

    A function rather than a field default: the default depends on another field, and
    a `model_validator` writing it back would leave `public_base_url` holding a
    derived value that looks configured -- which is the failure this prevents.
    """
    return settings.public_base_url or f"http://localhost:{settings.web_ui_port}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
