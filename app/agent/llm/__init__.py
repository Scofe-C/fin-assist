"""The model seam. One protocol, two implementations planned.

`base.LLMClient` is the entire surface `core.run_turn` sees, and that is what
makes replay regime A cost nothing to build: swapping in a client that reads
recorded responses tests the scaffolding -- context assembly, budget enforcement,
loop detection, truncation, trace propagation -- with no model and no money.

Regime A is deliberately not deferred. It is the precondition for putting chat in
front of a person, because without it every later prompt and model change ships
with nothing checking the parts that are supposed to be deterministic.
"""
