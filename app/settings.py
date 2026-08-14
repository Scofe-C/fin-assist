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
    llm_api_key: str = ""
    session_secret: str = ""
    internal_api_token: str = ""

    smtp_host: str = "mailhog"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "fin-assist@localhost"

    # -- the model --
    # Two settings and no more. `thinking_level` and `max_output_tokens` live as
    # constants in `agent/llm/gemini.py` because nothing varies them per
    # deployment, and both are recorded in `agent_run.model_params` either way.
    llm_model: str = "gemini-3.7-flash"
    # Tried in order when the one before is rate limited. A comma-separated
    # string rather than a list because pydantic-settings wants JSON for a
    # complex type, and `LLM_FALLBACK_MODELS=["a","b"]` in a .env file is a
    # thing people get wrong once each.
    llm_fallback_models: str = "gemini-3.5-flash,gemini-3.5-flash-lite"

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

    @property
    def model_chain(self) -> tuple[str, ...]:
        """The primary model followed by its fallbacks, in the order tried.

        One list rather than two settings to read, because every caller wants
        the whole chain: the client walks it on a rate limit, `Budget` has to
        find a price for every entry, and `model_params` records it.
        """
        rest = [m.strip() for m in self.llm_fallback_models.split(",") if m.strip()]
        return (self.llm_model, *rest)

    def require_secret(self, field: str) -> str:
        value = getattr(self, field)
        if not value:
            raise MissingSecretError(
                f"environment variable {field.upper()} is not set; see .env.example"
            )
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
