# Personal Finance Assistant

单用户自托管的投资组合追踪 + 事件驱动风险告警 + 可评测的 LLM 分析 agent。

**这份文件只放全局不变量。** 每个 block 的实现细节在 `docs/blocks/`，
改设计只改对应的 block 文档，不改这里。路由索引见 `docs/blocks/00-index.md`。

> ⚠️ **`docs/` 与 `MEMORY.md` 不在版本控制里**（见 `.gitignore`）。它们是本地私有的
> 设计推导与状态账本。新克隆的仓库里没有 `docs/blocks/`，本文件里所有指向它的引用
> 都会指空——换机器时手工拷贝过去。只有这份 `CLAUDE.md` 跟着仓库走。
>
> **代码库默认语言是英文**（注释 / docstring / 日志 / 测试消息 / 门禁输出），
> 由 `scripts/check_ascii_source.py` 强制。中文只出现在三处：本文件、`docs/`、
> `MEMORY.md`。前端 UI 的中英双语是 Block 06 的 i18n，与代码库语言无关。

差异化定位：不是又一个 portfolio tracker（Ghostfolio/Wealthfolio 已做透），
也不是又一个 multi-agent 分析 demo（TradingAgents 已做透），而是
**真实持仓账本 + 冻结版本化评测 + 成本可核算的单 agent**。

---

## Stack

| 层 | 选择 | 备注 |
|---|---|---|
| 后端 | Python 3.12+ · FastAPI · Pydantic v2 · `uv` | 唯一后端语言 |
| 数据库 | PostgreSQL 16/17 | 同时作为 job queue 与 transactional outbox |
| 缓存 | Redis 7.x（`--save ""`，无持久化） | 只存 last-price 与 rate-limit token bucket |
| 前端 | Next.js（App Router）· TypeScript · shadcn/ui · Tailwind | 薄 BFF，无业务逻辑 |
| 图表 | `lightweight-charts`（canvas，时序）+ `recharts`（SVG，小图） | |
| 数值 | `Decimal` · `numpy`/`arch`（仅 risk_model） | |
| 容器 | Docker Compose，6 service | |

**版本 pin 到 patch 级，lockfile 提交进仓库。** 禁止 `^` / `~`。
Docker base image 用 digest pin，不用 tag。

## Architecture

```
Finnhub WS ─┐
Binance WS ─┴→ streamer ──→ Redis lp:{id} ──┐
                                            │  每分钟 job
Alpaca / AkShare / Frankfurter → poller ──→ Postgres ──→ alert_engine
                                                              │ 同事务
                                                    outbox ──→ SMTP
浏览器 ─cookie─→ Next.js（server fetch）─token─→ FastAPI ─→ Postgres/Redis
```

6 个 service：`postgres` · `redis` · `web-api` · `web-ui` · `streamer` · `worker`
（`worker` 含 poller、alert_engine、outbox sender、agent run；`migrate` 是 one-shot）

16 个部件，一句职责一个：`market_clock` `providers/*` `ingest_stream` `ingest_poll`
`ledger` `valuation` `risk_model` `alert_engine` `outbox` `report` `agent_tools`
`agent_runtime` `numeric_verify` `evals` `web_api` `ui`

## Conventions

- **金额**：内部 `Decimal` / PG `NUMERIC`；JSON 边界一律**字符串**；
  唯一序列化入口 `format(d.normalize(), 'f')`（两者必须成对）
- **时间**：全链路 UTC + tz-aware；每条价格记录带 provider 给的 `as_of`；
  交易日/时段概念由 `market_clock` 独占，支持一天多时段（A股/港股午休）
- **复权**：`adjust_kind ∈ {raw, back}` 进主键。估值用 `raw`，
  收益率/技术指标/GARCH 用 `back`。函数签名必须显式声明期望哪种
- **append-only 表**：`txn` `alert_event` `user_preference` `report_narrative`
  `agent_run` `agent_tool_call`。改错记反向记录，不 UPDATE/DELETE
- **零 I/O 的 domain 层**：`domain/*` 不得 import `store` / `providers` / `asyncpg`
  （用 import-linter 强制）
- **每个外部 seam 有录制 fixture**，CI 零网络访问
- ⚠️ **"缺失"与"零"永不共用一个表示。** 这条已被三次独立需要：
  告警的 `INSUFFICIENT_DATA` ≠ `OK`；`portfolio_metric.value = NULL` ≠ `0`；
  回填报告的 `alerts.available = false` ≠ `alerts.fired = 0`。
  任何"算不出来"必须有独立表示，且前端渲染必须与"零"不同
- **四个独立版本号**：`prompt_version` `toolset_version` `skillset_version` `facts_version`。
  `prompt_version` 有三个命名空间独立演进：`chat@` · `report@` · `alert_enrich@`
- **错误格式**：RFC 9457 `application/problem+json`
- **Trace**：W3C `traceparent`；入队的 job payload 必须携带（DB 列非空强制）
- **skill frontmatter 本地扩展**：`x-loading: always | on_demand`（`name`/`description`
  仍严格符合 Agent Skills 标准，保证可移植）

## Do Not

金额与数值
- **禁止 `float` 处理金额**。`float(` 只允许出现在 `domain/risk_model.py`，
  其他任何文件出现即 CI 失败
- **禁止前端出现 `parseFloat` / `Number()`**，`lib/money.ts` 除外（eslint 规则）
- 出口转换用 `Decimal(repr(x))`，**绝不** `Decimal(x)`
- 禁止用 `numeric(10,2)` 之类装 crypto 数量（用 `qty` DOMAIN）

LLM 边界
- **LLM 绝不计算数字。** 所有数值由 `domain/` 算出、经 tool 返回，LLM 只读
- **agent tool 不含任何计算逻辑**，只做校验入参 / 调 services / 序列化。
  唯一例外：`context_retrieve`（读 `agent_tool_call` 表），已记录
- **skill 目录不得有 `scripts/`**。skill 自带脚本会绕过 tool 层与 numeric_verify
- **压缩绝不修改 `message` 表**。`message` 存真实发生的对话，
  `build_context()` 每次从它推导
- **摘要不得复述具体数字**（会变成无 `as_of` 的永久"事实"）
- **一个 Thread 内工具列表与偏好快照冻结**（prefix cache + 零指令冲突）
- **不得把持仓数据放进 prompt**，只能通过 tool 获取（缓存 + 正确性两个理由）
- **`source='default'` 且 `seen_at IS NULL` 的偏好，禁止称为"用户偏好"**

产品边界
- 不做方向预测、买卖信号、收益率预测
- 不用 LSTM/Transformer 做价格序列预测
- LLM 输出不得含方向性指令（"建议买入/卖出/加仓"）
- 不接实盘交易 API，不做下单
- 不安装任何第三方 skill

工程
- 不引入 Celery / TimescaleDB / pg_partman / ECharts / Tremor / 第三个运行时语言
- 不做通用表达式求值器（告警规则和 `calc` 算子都是固定白名单）
- 不做投机抽象：`providers/` 是唯一抽象点（因为有 ≥2 个真实实现）

## Commands

```bash
# 本地全栈（唯一支持的运行方式，Windows/Linux 一致）
docker compose -f compose.dev.yml up --build
docker compose -f compose.dev.yml down -v

# 后端
uv sync --frozen
uv run pytest                          # 全部
uv run pytest tests/unit -q            # domain 层，零 I/O
uv run pytest tests/contract -q        # 契约 + fixture 回放
uv run pytest tests/e2e -q             # 需要 compose 起着
uv run alembic upgrade head / downgrade -1

# 前端
pnpm install --frozen-lockfile
pnpm dev / build / lint
pnpm gen:api                           # openapi.json → TS types

# 门禁（CI 阻塞项，本地可单跑）
uv run python scripts/check_no_float_money.py
uv run lint-imports                    # domain 层隔离
uv run python scripts/check_openapi_drift.py
uv run python scripts/check_skills.py  # frontmatter / token 上限 / 工具名存在性
```

## Environment

`.env.example` 提交进仓库并注释每项获取方式。`.env` 在 `.gitignore`。

必需：`DATABASE_URL` `REDIS_URL` `FINNHUB_API_KEY` `ALPACA_KEY_ID`
`ALPACA_SECRET_KEY` `SMTP_*` `LLM_API_KEY` `SESSION_SECRET` `INTERNAL_API_TOKEN`
可选：`MARKETAUX_API_KEY` `ALPHAVANTAGE_API_KEY`

- 开发用 MailHog 收邮件，不发真实邮件
- `.gitattributes` 必须有 `*.sh text eol=lf`（否则 Windows checkout 后
  entrypoint 带 CRLF，容器报 `exec format error`，报错信息不指向真因）
- `compose.dev.yml` 里 `node_modules` 用 named volume，不用 bind mount（Windows 性能）
- 内存预算：全栈 < 600MB RSS；部署目标 2GB VPS

## Current Focus

**阶段 1 — Walking skeleton（进行中）**
范围：美股 + crypto 的 WS 路径，1 支股 + 1 个币，1 条规则，1 封邮件，1 个页面。
验收：回放 tick + 手动触发 3 次分钟评估 → MailHog **恰好 1 封**邮件，
`X-Trace-Id` 可 grep 出跨 6 进程完整链路，回升后转 RESOLVED 且不再发邮件。
详见 `docs/blocks/01-infra-scheduling.md`。

**阶段 2 — agent**
`numeric_verify` 的 L0/L1/L2 是 **chat 功能对外可用的硬门槛**。
在它就绪前，agent 只在本地开发环境跑，不接进 UI。

**阶段 3 — 报告与趋势**（Block 07）
**阶段 4 — eval / CI**（Block 08）。**Regime 3 的模式 A 必须在 chat 上线时就有**，
否则之后每一次模型或 prompt 变更都是无保护的。

**已知的最大单点风险**
- A股/港股数据依赖 AkShare（社区维护的爬虫，官方自述需频繁更新），无备选
- 免费档会被收紧：Finnhub 的历史 candle 已经从免费移入 premium 过一次。
  Block 08 的每日 provider 探活是唯一的早期预警

**八个 block 全部已设计。** 待定的是 Block 08 的 30 个 golden case 清单。
