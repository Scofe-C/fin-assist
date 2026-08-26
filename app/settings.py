"""Process configuration. Missing required values fail at startup, by name.

Two tiers of "required", split on purpose:

  required at boot   DATABASE_URL / REDIS_URL -- no role (web-api, streamer,
                     worker, migrate) can run without them, so their absence
                     should blow up the instant the process starts.

  required at use    provider keys, SMTP credentials, LLM key -- only the code
                     paths that actually call out need them. Making these
                     boot-required forces every developer to invent fake keys
                     just to bring compose up, which trains people to ignore
                     the check. So they fail loudly in require_secret()
                     instead, naming the same env var.

See the Configuration section of README.md and .env.example.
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
    # Declared and read by nothing, deliberately. It belongs to the browser cookie
    # session in Block 06, whose only authentication surface today is the internal
    # token below -- the BFF holds that server-side and there is one user. Kept
    # rather than deleted because `.env.example` has documented it since Unit 1 and
    # removing a variable a deployment may already have set is a bigger decision
    # than leaving one unread; named here so a reader does not go looking for the
    # caller. README no longer lists it as required, which it never was.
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
    # it is the address a *recipient* pastes into a browser, so it has to be the
    # published one, and inside compose the UI is `web-ui:3000` for nobody outside.
    #
    # Empty means "derive it", which is the `llm_provider` convention: a default
    # expressed as an absence rather than as a repeated literal. The literal is
    # what went wrong -- this field shipped defaulting to `http://localhost:3000`
    # on a box whose `.env` says `WEB_UI_PORT=3100`, so every report mail written
    # before this line carried a link to a port nothing listens on. Nothing failed;
    # the mail was delivered and read, and only clicking it would have said so.
    public_base_url: str = ""

    # -- the model --
    # Which provider answers, for every kind of turn. Empty is the normal setting
    # and means "the trigger decides" -- `agent.llm.factory.TRIGGER_PROVIDERS`
    # holds that decision, because it needs to know which models each provider has
    # and that is the client's business, not this file's.
    #
    # Exactly the semantics `llm_model` below already carries for the chain, and it
    # replaces a hard default that was measured wrong. Unit 24 set this to
    # `deepseek` on a "Say hi" smoke test; Unit 25 ran one real three-tool risk
    # question and the ranking inverted -- 115.0s and 16,824 output tokens against
    # 8.9s and 1,565. A smoke test measures the connection, not the turn.
    #
    # Naming a provider here still works and still wins everywhere, which is how
    # both stay usable. Both remain development and demo surfaces only -- see
    # ARCHITECTURE.md, product boundaries, where paying is shown not to be the
    # axis.
    llm_provider: Literal["", "gemini", "deepseek", "ollama"] = ""
    # Empty means "whatever this provider ships as its default chain", which is
    # what makes switching provider one variable instead of three. A named model
    # here is honoured and checked against the provider, so a chain left pointing
    # at the previous provider's models fails at startup rather than on the first
    # request.
    #
    # `thinking_level` and `max_output_tokens` are not settings: nothing varies
    # them per deployment, they live as constants in the client, and both are
    # recorded in `agent_run.model_params` either way.
    llm_model: str = ""
    # Tried in order when the one before is rate limited. A comma-separated
    # string rather than a list because pydantic-settings wants JSON for a
    # complex type, and `LLM_FALLBACK_MODELS=["a","b"]` in a .env file is a
    # thing people get wrong once each.
    llm_fallback_models: str = ""

    # Where a local Ollama is listening, and how much context to ask it for.
    #
    # Not a secret and therefore not behind `require_secret`: a local model has no
    # credential, which is the whole of what makes it the third provider rather
    # than a third key. It still gets a setting rather than a constant, because the
    # address genuinely differs per process -- from a developer's shell the server
    # is on `localhost`, and from inside a container it is on the host, which on
    # Docker Desktop is `host.docker.internal`. `compose.dev.yml` sets that; this
    # default is the one a shell wants.
    ollama_base_url: str = "http://localhost:11434"
    # The context window every request asks for, and the ceiling the client refuses
    # a truncated answer against.
    #
    # A setting rather than a constant, unlike `max_output_tokens`, because it is
    # the one knob a different card really does change: the KV cache is VRAM, and
    # `app/agent/llm/ollama.py` carries the measured table -- 16,384 is the largest
    # window that keeps a 7B model wholly in VRAM on 8GB, and 32,768 spills a fifth
    # of it onto the CPU. A larger card raises this; a smaller one lowers it.
    #
    # That module also explains why leaving it to the server's own default is the
    # failure this provider is most likely to have: measured at 8,192 here, which
    # silently cuts a prompt this build considers well within budget.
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
    # Default 'none': the streamer runs with no feed at all rather than
    # failing to start, which is what lets every other service be brought up
    # and exercised before a provider exists.
    #
    # These name the feed, not the stored provenance: STREAM_SOURCE=finnhub
    # runs a provider whose name -- and so whose instrument_alias.src and
    # Tick.src -- is finnhub_ws, because a finnhub_rest path against the same
    # instruments follows later.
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
    # Which streamer instances this deployment runs, read by **web-api only** and
    # by nothing that streams. A streamer knows which one it is from its own
    # STREAM_SOURCE; /metrics has to enumerate processes it is not, and web-api
    # deliberately carries no STREAM_* environment of its own.
    #
    # A declaration rather than an observation, and the difference is the point.
    # Scanning `hb:streamer*` would make the label set a function of live Redis
    # state, so a dead instance whose TTL expired would vanish from the metric --
    # and, more importantly, nothing could then pin the label set against
    # compose. This default is the tracked declaration, which is why the test
    # that compares it to the streamer services in compose.dev.yml can exist.
    #
    # Comma-separated for `model_chain`'s reason: pydantic-settings wants JSON for
    # a complex type, and STREAM_INSTANCES=["a","b"] in a .env is a thing people
    # get wrong once each.
    stream_instances: str = "binance,finnhub"

    @property
    def model_chain(self) -> tuple[str, ...]:
        """The configured chain, or empty when nothing was configured.

        One list rather than two settings to read, because every caller wants
        the whole chain: the client walks it on a rate limit, `Budget` has to
        find a price for every entry, and `model_params` records it.

        Empty is a real answer and not a missing one -- it means "this deployment
        named no model", and `agent.llm.factory` substitutes the chosen provider's
        default. Resolving that here would need settings to know what models each
        provider has, which is the client's business.

        Fallbacks are ignored when no primary is named. A chain is a unit: half a
        configured chain plus half a default one is a combination nobody chose.
        """
        if not self.llm_model:
            return ()
        rest = [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]
        return (self.llm_model, *rest)

    @property
    def declared_streamers(self) -> tuple[str, ...]:
        """The streamer instances /metrics should enumerate.

        Empty is a real answer: a deployment running no streamer exports no
        streamer series, which is not the same as exporting zeros. It is also the
        one thing this property cannot distinguish from a misconfiguration, so the
        default is populated and a test pins it against compose.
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

    A function rather than a field default, because the default depends on another
    field and pydantic-settings evaluates defaults before the instance exists. A
    `model_validator` could write it back, but then `public_base_url` would hold a
    derived value that looks configured -- and the whole failure this exists to
    prevent was a configured-looking literal that nobody had configured.
    """
    return settings.public_base_url or f"http://localhost:{settings.web_ui_port}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
