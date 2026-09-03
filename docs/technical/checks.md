# Engineering gates

What `scripts/check_all.py` runs, and what each check forbids. All of it runs
locally in about 85 seconds and none of it touches the network.

`uv run python scripts/check_all.py` runs seventeen checks in about 85 seconds and
reports `PASS` / `FAIL` / `SKIP` as three distinct outcomes. The three test tiers that
run are 75 of those seconds and the ten static gates together are under 10, so the
budget moves with the suite rather than with the gate list. The four `pytest` rows
read their own tally out of pytest's summary line rather than trusting the exit code,
because a tier that skipped every test also exits 0 -- so a row over any skip reports
`SKIP` with the count, and a `PASS` always carries how much ran:

| Gate | Enforces |
|---|---|
| `ruff` | lint and import order |
| `check_no_float_money.py` | `float(` appears only in `domain/risk_model.py` |
| `check_ascii_source.py` | source stays ASCII / English-only |
| `lint-imports` | `domain/` imports no `store`, `providers` or driver |
| `check_openapi_drift.py` | committed `openapi.json` matches the code |
| `check_api_types_drift.py` | committed `frontend/lib/api-types.ts` matches `openapi.json` |
| `check_frontend_token.py` | `INTERNAL_API_TOKEN` is read in exactly one frontend module |
| `check_frontend_money.py` | no `parseFloat`, `Number(` or `.toNumber(` outside `lib/money.ts` |
| `check_message_catalogues.py` | `en.json` and `zh.json` agree on keys and placeholders |
| `check_doc_links.py` | every `](FILE.md#anchor)` between the tracked docs resolves |
| `check_skills.py` | skill frontmatter, token ceilings, tool names exist |
| `pytest tests/unit` | the domain and decoder tests; zero services required |
| `pytest tests/contract` | contract + fixture replay (needs live Postgres) |
| `pytest tests/eval` | Regime 3 mode A: replayed prose against live tools in a frozen world |
| `pytest tests/e2e` | the acceptance against the running stack; `--e2e` only |
| `eslint` | the frontend money rules, including decimal.js's own `toNumber()` |
| `vitest` | the pure frontend modules: money formatting, SSE framing |

The unit suite passes with no Postgres, no Redis and no network. `ci.yml` runs
most of this list -- the static gates, the Linux and Windows unit matrix, the
contract suite against a real Postgres **and** Redis, and the regime A eval --
and its own header enumerates the delta rather than summarising it. **Four rows
run here and not there**: `check_message_catalogues.py`, `vitest`, api-types
drift, and `tests/e2e`. That is why `check_all.py` is still what guards a commit
locally, and closing those four is the remaining CI work.

The delta runs the other way too, and that half is the dangerous one. Three
things are CI-only on purpose -- `next build`, the alembic up/down/up round-trip,
and the lockfile freshness that rides on `uv sync --frozen` and `pnpm install
--frozen-lockfile` -- because each needs something this list does not have: a
`node_modules`, a live Postgres, a clean checkout. The money scan was
CI-only by accident: an inline `grep` in `ci.yml` with no local caller. It went
red on `main` and stayed red across two units while this list reported everything
green, because the only person who could have seen it was reading a red cross on
a push rather than a `FAIL` before one. It is `check_frontend_money.py` now, and
the rule that follows is that a new gate's first question is how `check_all.py`
runs it, not how `ci.yml` does.

The three tiers differ in what they are allowed to assume, and the difference is
the point rather than a convenience:

| Tier | Needs | Sees |
|---|---|---|
| `unit` | nothing | pure functions, every branch, in milliseconds |
| `contract` | Postgres + Redis | real SQL and real Lua, but every job boundary is a function call |
| `e2e` | the whole stack | the boundaries themselves -- a different process reading what this one wrote |

Only the third can catch a class of bug Unit 5 shipped twice: the mail send was
logged under the wrong traceparent, which is only wrong once the send happens in
another process. `e2e` is opt-in because it waits on the worker's own scheduler
and takes about three minutes, and a gate that slow stops being run.
