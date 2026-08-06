"""进程配置。缺必需项即启动失败，并点名缺的是哪一个。

两级必需性，刻意区分：

  启动必填  DATABASE_URL / REDIS_URL —— 任何角色（web-api / streamer / worker /
            migrate）没有它们都跑不起来，缺失就该在启动瞬间炸。

  取用必填  provider key / SMTP 凭据 / LLM key —— 只有真正用到的代码路径才需要。
            把它们做成启动必填，会逼开发者填一堆假 key 才能把 compose 起起来，
            反而训练出「忽略这个检查」的习惯。所以改为在 require_secret() 取用
            时 fail loud，报错同样点名 env var。

见 CLAUDE.md Environment 与 .env.example。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class MissingSecretError(RuntimeError):
    """取用了一个未配置的密钥。消息里必须点名 env var，否则排查成本极高。"""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── 启动必填 ──
    database_url: str
    redis_url: str

    # ── 取用必填（默认空串，require_secret() 把关）──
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

    # ── 可选 ──
    marketaux_api_key: str = ""
    alphavantage_api_key: str = ""

    # ── 非密钥的运行参数 ──
    # 评估节奏是纯性能旋钮，改它不改变告警语义（01-infra-scheduling.md §3）。
    evaluate_interval_seconds: int = Field(default=60, ge=10, le=600)
    heartbeat_interval_seconds: int = Field(default=10, ge=1, le=120)
    # 探针容忍几个心跳周期没写入。3 个周期给一次 GC 停顿留余量。
    heartbeat_stale_factor: int = Field(default=3, ge=2, le=10)

    def require_secret(self, field: str) -> str:
        value = getattr(self, field)
        if not value:
            raise MissingSecretError(
                f"环境变量 {field.upper()} 未配置。获取方式见 .env.example。"
            )
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # 值从环境读，不从调用方来
