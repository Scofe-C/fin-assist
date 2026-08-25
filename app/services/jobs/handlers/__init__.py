"""Job handlers. Importing this package registers all of them.

Every module listed here must be imported for its @register decorator to run.
A handler that is never imported is a handler that does not exist, and the
symptom is jobs going 'dead' for lack of a handler rather than an import error.
scheduler.validate_schedule() turns that into a startup failure.
"""

from app.services.jobs.handlers import (  # noqa: F401
    agent_report,
    backfill_instrument,
    compute_portfolio_metric,
    daily_bars,
    daily_fx,
    enrich_alert_narrative,
    ensure_partitions,
    evaluate_alerts,
    evaluate_trend_alerts,
    expire_stale_proposals,
    report_narrative,
    send_outbox,
)

__all__ = [
    "agent_report",
    "backfill_instrument",
    "compute_portfolio_metric",
    "daily_bars",
    "daily_fx",
    "enrich_alert_narrative",
    "ensure_partitions",
    "evaluate_alerts",
    "evaluate_trend_alerts",
    "expire_stale_proposals",
    "report_narrative",
    "send_outbox",
]
