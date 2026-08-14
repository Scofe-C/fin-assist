"""The agent harness: the tool loop and everything that bounds it.

`core.run_turn` is the only entry point, and it does not know that FastAPI, SSE
or psycopg exist. Block 04 rejected Codex's JSON-RPC-over-stdio for the reason
that made it necessary there and does not apply here -- Codex has four clients,
this has one -- while keeping the decoupling it buys, using Python module
boundaries instead of a wire protocol.

Three callers are planned and they are all one Turn: chat streams it over SSE,
report drives it from a job, eval replays it. That is why `agent_run` needed no
new table.
"""
