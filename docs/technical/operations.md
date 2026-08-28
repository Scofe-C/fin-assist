# Running it

Docker Compose is the only supported way to run the stack, and it behaves
identically on Windows and Linux.

```bash
cp .env.example .env        # fill in what you have; provider keys are not
                            # needed for the replay path
docker compose -f compose.dev.yml up --build
docker compose -f compose.dev.yml down
```

`down` keeps the data. **`down -v` deletes the `pgdata` volume and with it the
ledger** -- take a backup first, and see below for what that means.


| Service | URL |
|---|---|
| API | http://localhost:8000/healthz `/readyz` `/metrics` `/v1/chat` `/v1/positions` |
| UI | http://localhost:3000 |
| MailHog | http://localhost:8025 |
| pgweb | http://localhost:8081 -- browse the tables, dev only |

`pgweb` is a development table browser, in the same category as MailHog: it never
ships, and it exists because there is no read API yet, so `psql` was the only way to
look at what the rest of the stack produces. It is the one service bound to
`127.0.0.1` rather than `0.0.0.0` -- an unauthenticated database console reachable
from the network is a different class of exposure from a health endpoint.

Asking it something, which needs `LLM_API_KEY` and `INTERNAL_API_TOKEN` set:

```bash
curl -N http://localhost:8000/v1/chat \
  -H "X-Internal-Token: $INTERNAL_API_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"question":"what is BTCUSDT trading at?"}'
```

The stream is `progress` events naming each tool, then one `answer`. Losing the
connection does not lose the answer: `GET /v1/chat/runs/{run_id}` returns it, and
the run is never re-run. The token is a shared secret between the BFF and the API
and never reaches a browser; an unconfigured one refuses every caller rather than
allowing all of them.

Backend development:

```bash
uv sync --frozen
uv run pytest tests/unit -q             # domain layer, zero I/O
uv run pytest tests/contract -q         # contracts + fixture replay
uv run alembic upgrade head             # or downgrade -1
uv run python scripts/check_all.py      # everything, ~35s
uv run python scripts/check_all.py --fast   # skip anything needing services
uv run python scripts/check_all.py --e2e    # plus the acceptance, ~3min
```

Two scripts call out to the network and are therefore never gates, never in
`check_all.py` and never in CI:

```bash
uv run python scripts/capture_llm_fixture.py tools    # re-record a real exchange
uv run python scripts/try_agent_turn.py "what is BTCUSDT trading at?"
```

`try_agent_turn.py` is one real agent turn against the running stack -- context
assembly, tools, budget, compaction, `numeric_verify` and the model, in one call.
The endpoint has taken over as the way a person asks a question; the script stays
because it prints the outcome, the verdict and the budget in one screen, which is
what you want when the thing under investigation is the turn rather than the
transport. Like the endpoint, it withholds the prose when verification failed
rather than printing an answer the checks rejected.

Frontend development:

```bash
cd frontend
cp .env.local.example .env.local     # API_BASE_URL + INTERNAL_API_TOKEN
corepack pnpm install
corepack pnpm dev                    # http://localhost:3000, full HMR
corepack pnpm lint && corepack pnpm build
```

The compose stack deliberately gives `web-ui` no source bind mount -- bind mounts
are slow on Windows and `next dev`'s many small reads are the worst case for them
-- so the fast loop is `pnpm dev` on the host against the API compose already
publishes on 8000. The cost is real and has to be paid: that loop runs `next dev`
rather than the standalone build the image ships, so **`pnpm build` before every
commit and `docker compose -f compose.dev.yml up --build web-ui` before review**.

`lib/api-types.ts` is generated from `openapi.json` and **committed**, because the
image is built with `./frontend` as its context and cannot reach the spec.
Regenerate after any API change:

```bash
uv run python scripts/check_api_types_drift.py --write
```

## Backups, and why there is a script for it

The ledger is the only thing in here that cannot be re-fetched. Bars, FX rates
and ticks all rebuild from a provider; `txn` is hand-entered, append-only, and a
correction appends a second row rather than editing the first -- so there is no
copy of it anywhere else, and nothing in the product removes a row either.

```bash
python scripts/backup_db.py           # -> backups/fin-<utc-stamp>.dump, verified
python scripts/backup_db.py --keep 30
```

Two things it does that a bare `pg_dump` does not. It **verifies every dump**,
with no flag to turn that off: `pg_restore --list` reads the archive's table of
contents, so a dump truncated by a full disk fails now rather than three months
from now when it is the only copy. And it writes **outside the volume it is
backing up** -- `backups/` is on the host and gitignored, because a dump stored
in `pgdata` is deleted by the same command that makes you need it.
`FIN_BACKUP_DIR` overrides the destination.

The verify step earned its keep on its first run. The dump was fine and the
*check* was broken: `pg_restore --list /dev/stdin` looks like the obvious form
and fails with `did not find magic string in file header`, because a
custom-format archive has to be seekable and the stdin `docker compose exec -T`
hands over is not. That is the exact shape of failure this script exists to
catch, met immediately.

Restore is printed rather than performed -- it is destructive and belongs to a
person who has decided to do it:

```bash
docker compose -f compose.dev.yml exec -T postgres \
  pg_restore -U fin -d fin --clean --if-exists < backups/fin-<stamp>.dump
```

**A backup that has never been restored is not a backup.** Restoring into a
scratch database is the non-destructive way to prove one, and it is worth doing
after the first backup rather than after the first loss:

```bash
docker compose -f compose.dev.yml exec -T postgres createdb -U fin fin_restore_test
docker compose -f compose.dev.yml exec -T postgres sh -c \
  'cat > /tmp/r.dump && pg_restore -U fin -d fin_restore_test --no-owner /tmp/r.dump' \
  < backups/fin-<stamp>.dump
# compare, then:
docker compose -f compose.dev.yml exec -T postgres dropdb -U fin fin_restore_test
```

## The walking-skeleton acceptance

One drawdown, one mail, one recovery, across the processes on the alert path.
Nothing is mocked and no network is used.

It is automated, and that is the version to reach for first:

```bash
docker compose -f compose.dev.yml up -d      # no replay path needed
uv run pytest tests/e2e -q                   # about three minutes
```

The test invents its own user, instrument and recipient address, so it neither
reads nor disturbs the seeded dev rule, and it deletes its own rows afterwards.
It skips -- rather than failing -- when Postgres, Redis, MailHog or the worker is
not up, and says which one.

The manual procedure below is what to read when the automated one fails, since a
timeout tells you delivery stopped but not where. It uses the replay fixture and
the seeded rule instead -- so it needs the **replay profile**, and the two live
streamers stopped. `fixtures/ticks/dev.jsonl` and this recording both cover
instruments the live feeds cover, and two feeds over one instrument make a
`minute_bar` row that sums both:

```bash
docker compose -f compose.dev.yml up -d --build
docker compose -f compose.dev.yml stop streamer-crypto streamer-equities
STREAM_REPLAY_PATH=/app/fixtures/ticks/alert_drawdown.jsonl \
  docker compose -f compose.dev.yml --profile replay up -d streamer-replay
```

The recording loops every five minutes: 190 seconds at 6% below the reference
price migration 016 seeds, then 100 seconds back at it. Expect, within two
loops:

| Minute | What the worker logs | Why |
|---|---|---|
| 1 | `OK -> INSUFFICIENT_DATA` | only if Redis still holds a price from an earlier session. A CRYPTO quote over 30 seconds old is refused rather than used, which is the guard working |
| 2 | `INSUFFICIENT_DATA -> OK` | recovery returns to the snapshot state; the condition is evaluated on the *next* cycle, not this one |
| 3 | `OK -> PENDING` | the drawdown is past 5% and the sustain clock starts |
| 4 | `PENDING -> FIRING` | 60 seconds held. The `outbox` row is written in this transaction |
| 4 + 20s | `mail sent` | the row waits 20 seconds first -- that window belongs to `enrich_alert_narrative`, which does not exist yet, so **the first 20 seconds look like nothing happened** |
| 5 | `FIRING -> RESOLVED` | recovered past the hysteresis band. No second mail |

Then check the three things that are actually being asserted:

```bash
# 0. Start from an empty inbox. MailHog keeps mail across restarts, so a
#    previous run's message counts as this run's duplicate. Ask how many mails
#    the run produced, not how many exist.
curl -s -X DELETE localhost:8025/api/v1/messages

# 1. Exactly one mail
curl -s localhost:8025/api/v2/messages | python -c "import json,sys; print(json.load(sys.stdin)['total'])"

# 2. One trace id across the chain
docker compose -f compose.dev.yml logs | grep "<trace_id from the mail's event row>"

# 3. The state machine's own account of itself
docker exec fin-assist-postgres-1 psql -U fin -d fin \
  -c "SELECT from_state, to_state, reason, trace_id FROM alert_event ORDER BY id"
```

Two things that will otherwise look like bugs:

- **The second loop does nothing.** After `RESOLVED` the alert stays there until
  the trading day rolls over. That is the transition table, not a stall.
- **The seeded reference price ages.** It is `current_date - 1` at migration
  time, and once more than `staleness.REFERENCE_MAX_MISSED_SESSIONS` (3) sessions
  have traded since it, every evaluation becomes `INSUFFICIENT_DATA` rather than
  measuring against a stale number. The seeded instrument is CRYPTO, which trades
  every day, so that is four days. Re-run the seed to reset it:

  ```bash
  docker compose -f compose.dev.yml run --rm migrate alembic downgrade -1
  docker compose -f compose.dev.yml run --rm migrate alembic upgrade head
  ```

Frontend:

```bash
pnpm install --frozen-lockfile
pnpm dev / build / lint
pnpm gen:api                            # openapi.json -> TypeScript types
```

## Loading a demo portfolio

Load a simulated portfolio for the seeded demo user:

```bash
uv run python scripts/seed_demo_portfolio.py          # idempotent; run it twice
uv run python scripts/seed_demo_portfolio.py --show   # fold and print, write nothing
```

Then fetch the prices it is valued against:

```bash
uv run python scripts/backfill_daily_bars.py --years 3   # keyless; ~1100 bars per coin
```

Not optional in practice, though nothing fails without it. The nightly `daily_bars`
job reaches back a week, so until this has run the daily history is a week deep: the
third display tier has little to fall back on when the streamer stops, and
`tests/contract/test_demo_fixture.py` -- which checks every recorded trade price
against the day it claims to have happened on -- **skips** rather than passes.

The trades live in `fixtures/portfolio/demo_txns.jsonl`, one per line, hand-written
and invented -- **no real portfolio goes through the free model tier**. The crypto
prices are values those instruments really traded at on those dates, checked by the
test above; the equities have no daily source until Alpaca, so theirs are unchecked. A data file
plus a loader rather than a fourth seed migration, because `txn` is append-only: a
migration's `downgrade` would have to `DELETE FROM txn` and so would be the first
thing to break the invariant its own table exists to hold.

Reports for the periods that closed before this system existed:

```bash
uv run python scripts/backfill_reports.py --user 1 --dry-run      # the plan, no writes
uv run python scripts/backfill_reports.py --user 1 --months 12    # figures only, free
uv run python scripts/backfill_reports.py --user 1 --months 12 --narrative
```

Nothing needs it -- `agent_report` writes each week and month as it closes -- but a
clone's archive is empty until a period ends, and the whole history has always been
computable: `txn` carries the real `trade_date` and `daily_bar` reaches three years
back. `--narrative` is opt-in because it spends about $0.02 a report.

**It sends no mail on any path**, and that is not a flag: the `outbox` row for a
report is written by `agent_report`, a job this script does not run. Nobody wants
twelve emails at once.

Then ask a question that needs them:

```bash
uv run python scripts/try_agent_turn.py "what do I hold and what is my unrealized P&L?"
```

## Reading the logs

Every service logs one JSON object per line with `trace_id` as a top-level field.
`scripts/logs.py` reads them all back as a single timeline, ordered by each
record's own timestamp rather than by the order Docker happened to receive it:

```bash
uv run python scripts/logs.py                       # last 15m, every service
uv run python scripts/logs.py --errors              # WARNING and above
uv run python scripts/logs.py --trace d82b0a1b0638  # one chain, every process
uv run python scripts/logs.py --service worker --since 2h
uv run python scripts/logs.py --grep outbox --since 24h
```

`--trace` is the one that matters, and it is the skeleton-acceptance criterion
made cheap. One id follows an alert from the scheduler enqueueing the evaluation,
through the state transition, to the mail leaving thirty seconds later in a
*different job* -- which is how you can see that the send is logged under the
evaluation's traceparent and not its own. That was a real defect, found by hand,
and this is what checks it stayed fixed.

Two things it deliberately does rather than the tidier alternative. Logs are
bounded in `compose.dev.yml` (10MB x 5 per service) because Docker's `json-file`
default carries no rotation options at all and the file grows until the disk
does -- measured at 3-4MB a day across this stack. And a line that is not our JSON
is **shown**, not dropped: four of the eleven services are third-party images that
log plain text, and a tool that kept only what it could parse would hide
postgres reporting its own errors. Lines stating no level at all are excluded from
`--errors` and counted in the footer, so their absence is visible.

## Stack

| Layer | Choice |
|---|---|
| Backend | Python 3.12 - FastAPI - Pydantic v2 - `uv` |
| Database | PostgreSQL 17, also the job queue and the transactional outbox |
| Cache | Redis 7 (`--save ""`, no persistence): last price and rate-limit bucket only |
| Frontend | Next.js App Router - TypeScript - Tailwind (shadcn/ui planned), thin BFF with no business logic |
| Charts | None. The geometry is hand-built in `frontend/lib/money.ts`, the one module allowed a JS number; `lightweight-charts` and `recharts` are installed and unimported |
| Numerics | `Decimal` everywhere; `numpy` confined to `risk_model`. `arch` is not installed -- see `status.md` on Regime 2 |
| Containers | Docker Compose, eleven services declared: seven long-lived (the streamer is one process per feed), a one-shot `migrate`, and three development-only |

Versions are pinned to the patch level with no `^` or `~` ranges, and lockfiles
are committed. Base images are pinned by digest.

Deployment target is a 2GB VPS. Measured idle footprint of the full stack is
245MiB RSS against a 600MB budget; the backend image is 316MB and the frontend
image is 285MB.

## Configuration

`.env.example` is committed and documents where to obtain every value.

**Two tiers, and the difference is deliberate** (`app/settings.py`). `DATABASE_URL`
and `REDIS_URL` have no default and fail when settings are constructed -- nothing
in this system does anything useful without them. Every other secret defaults to
empty and fails on the one code path that needs it, through `require_secret()`,
which names the variable, so only the feature you actually reach complains.

**One service is now an exception to that, and it is worth reading before the
first `up`.** Since the market source became real, compose starts
`streamer-crypto` (Binance, no credential) and `streamer-equities` (Finnhub,
which needs `FINNHUB_API_KEY`). With no key that one service logs a single record
naming the variable and exits 2, and `restart: unless-stopped` loops it; nothing
else in the stack is affected, and the crypto feed is live either way. For a
stack that is healthy with **no keys and no network**, use the replay profile:

```bash
docker compose -f compose.dev.yml stop streamer-crypto streamer-equities
docker compose -f compose.dev.yml --profile replay up -d streamer-replay
```

While the replay profile is what is running, `/metrics` exports no streamer
series. That is by design rather than a fault: web-api enumerates a *declared*
list (`STREAM_INSTANCES`, default `binance,finnhub`) because it cannot ask a
container which feed it opened, and a declared instance that is not running looks
exactly like a dead one -- absent, never zero. Set `STREAM_INSTANCES=replay` on
web-api if you want the series while replaying.

Note that Finnhub allows one connection per key, so `scripts/capture_ws_fixture.py`
cannot run while `streamer-equities` is up -- and the symptom of trying is silence
for one of them rather than an error.

Needed at startup: `DATABASE_URL` `REDIS_URL`. Needed by the feature that uses it:
`INTERNAL_API_TOKEN` (every `/v1` call), the selected LLM provider's key (a chat
turn), `FINNHUB_API_KEY` (the equities feed, which the default stack starts) or
`ALPACA_*` (historical daily bars; a paper-trading credential is enough),
`SMTP_*` (real mail rather than MailHog). Read but not yet enforced anywhere:
`SESSION_SECRET`, which belongs to the cookie session Block 06 describes and has
no reader until that lands.

**Switching provider is one variable.** `LLM_PROVIDER` is `gemini` (the default),
`deepseek` or `ollama`. The two hosted ones each have their own key -- `LLM_API_KEY` from
[Google AI Studio](https://aistudio.google.com/apikey),
`DEEPSEEK_LLM_API_KEY` from
[DeepSeek](https://platform.deepseek.com/api_keys) -- because they are separate
accounts and one shared variable would have to be re-pasted to switch. The name
matters: settings are read with `extra="ignore"`, so a variable that does not
match a field -- `GEMINI_API_KEY`, say -- is discarded in silence, and the failure
looks like a key that is configured and does nothing.

`LLM_MODEL` and `LLM_FALLBACK_MODELS` are both optional and empty means "this
provider's default chain", which is what keeps the switch to one variable. Name a
model and it is checked against the provider before anything opens a socket, so
`LLM_PROVIDER=deepseek` left beside a Gemini `LLM_MODEL` fails naming both
variables instead of dying on its first request. Every entry also needs a price in
`agent/budget.py`, or degrading to it ends the turn it was meant to save.

**`ollama` is the local one and needs no key.** It reaches a model running on the
machine, so what it needs instead is an address and a context window:
`OLLAMA_BASE_URL` (which differs per *process* -- a shell reaches `localhost`, a
container reaches the host, and `compose.dev.yml` sets that) and `OLLAMA_NUM_CTX`.
The second is not decoration. Ollama silently truncates a prompt longer than its
context window -- 200, no error, and the part it drops is the front, which is the
system prompt -- so the client sends the window explicitly and refuses any response
whose own `prompt_eval_count` reached it. 16,384 is the default because it is the
largest window that keeps a 7B model wholly in VRAM on an 8GB card; a bigger card
can raise it. Expect a cold model load of a few seconds to half a minute, which is
why no *trigger* defaults to it: naming it in `LLM_PROVIDER` is how it is used.

**Neither hosted provider may be pointed at a real portfolio, and paying does not
change that.** Gemini's free tier is excluded by Google's terms for the Unpaid Services;
DeepSeek has no free tier at all and is excluded anyway, because its privacy policy
says inputs train their models and the opt-out it offers is a consumer-product
setting with no verified API equivalent. The rule is about the provider's
commitment rather than the price -- see `ARCHITECTURE.md`, product boundaries --
and a new provider's terms belong in `.env.example` beside its key.

Development uses MailHog as the mail sink, so no real mail is ever sent.
