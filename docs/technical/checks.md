# Engineering gates

What `scripts/check_all.py` runs, and what each check forbids. All of it runs
locally in about 70 seconds and none of it touches the network.

`uv run python scripts/check_all.py` runs sixteen checks in about 70 seconds and
reports `PASS` / `FAIL` / `SKIP` as three distinct outcomes. The four `pytest` rows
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
