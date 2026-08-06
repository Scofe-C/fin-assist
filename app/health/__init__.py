"""Health semantics.

web-api uses HTTP: /healthz for liveness, /readyz for readiness.
streamer and worker are bare loops with no HTTP surface, so they use an exec
probe instead:

    python -m app.health.probe streamer|worker

Reasoning: neither process gets an HTTP server, so the memory budget is
unchanged -- and one of the stated reasons for splitting streamer into its own
process was to keep HTTP handling out of it.
"""
