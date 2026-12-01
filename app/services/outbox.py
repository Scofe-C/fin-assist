"""The outbox sender: the only thing in the codebase that talks to SMTP.

Runs every 30 seconds as the `send_outbox` job. Each pass claims a handful of
due rows, tries to send them, and records what happened -- there is no queue in
memory, no retry timer, and no state that survives the process. Everything the
sender knows is in the table, which is what makes a SIGKILL mid-send survivable:
the transaction rolls back, the row is unlocked, and the next pass tries again.

At-least-once. `dedup_key` prevents duplicate rows, not duplicate sends: a mail is
sent again if SMTP accepted it before the commit, or if the job lost its lease mid-send.

## Two failure kinds, not one

The same split the job runner uses, for the same reason. A refused connection is
the SMTP server being down and will succeed later; a rejected recipient will
never succeed and must not burn five retries pretending it might. Collapsing
them means a typo in an address looks exactly like an outage for two and a half
minutes, and then stops looking like anything at all.

## Why stdlib smtplib on a thread

`smtplib` is synchronous, and calling it directly from the worker's event loop
would stall every other job for the duration of the SMTP conversation. A thread
costs nothing here -- one mail every 30 seconds at the very most -- and the
alternative is adding an async SMTP client for a single call site. Block 01's
engineering boundaries are explicit that a dependency has to earn its place.
"""

from __future__ import annotations

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from psycopg import AsyncConnection

from app.logging_setup import get_logger
from app.settings import get_settings
from app.store import outbox as outbox_store
from app.tracing import child_of, current, set_current

log = get_logger(__name__)

# How many mails one pass may send. Small on purpose: the pass holds a row lock
# for its whole duration, and a backlog is better drained over several 30-second
# passes than held in one long transaction.
BATCH = 10

# Seconds, per send. Two passes cannot overlap regardless -- the worker runs one
# job at a time -- so what this bounds is how long a hung server can hold one
# transaction and its row locks open: BATCH * SMTP_TIMEOUT, 100 seconds at the
# current values. Nothing else reads those rows, so a long pass delays delivery
# rather than blocking anything, and `fin_outbox_pending` is what makes the
# delay visible.
SMTP_TIMEOUT = 10


class Sender(Protocol):
    """Injected so tests never open a socket."""

    def __call__(self, message: EmailMessage) -> None: ...


@dataclass(frozen=True, slots=True)
class SendResult:
    claimed: int = 0
    sent: int = 0
    retried: int = 0
    abandoned: int = 0
    permanent: int = 0


class PermanentSendError(Exception):
    """The mail will never be accepted. Do not retry."""


def smtp_sender(message: EmailMessage) -> None:
    """Deliver one message. Blocking; always called through a thread."""
    settings = get_settings()
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT) as smtp:
            if settings.smtp_user:
                # MailHog needs neither, and asking for STARTTLS from a server
                # that does not offer it fails the whole send. Credentials
                # being set is the signal that this is a real server.
                smtp.starttls()
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
    except (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused) as exc:
        raise PermanentSendError(str(exc)) from exc
    except smtplib.SMTPResponseException as exc:
        # 5xx is a refusal, 4xx is "try again later". Treating every SMTP error
        # as permanent would abandon mail during a restart of the mail server.
        if 500 <= exc.smtp_code < 600:
            raise PermanentSendError(f"{exc.smtp_code} {exc.smtp_error!r}") from exc
        raise


async def send_pending(
    conn: AsyncConnection,
    *,
    limit: int = BATCH,
    sender: Sender | None = None,
) -> SendResult:
    """Send every due mail this pass can claim.

    One row per iteration rather than one batch statement, so a single bad
    recipient cannot take the rest of the batch down with it.
    """
    deliver = sender or smtp_sender
    due = await outbox_store.claim_due(conn, limit)
    result = SendResult(claimed=len(due))
    own_trace = current()

    for mail in due:
        # Log this send under the trace of the evaluation that queued it, not
        # under this job's own. Otherwise the chain breaks at its last and most
        # interesting hop: the tick, the transition and the mail would each
        # carry a different trace id, and "one X-Trace-Id greps out the whole
        # chain" -- the acceptance criterion -- would be false. A child span
        # rather than the same span, because this is a different unit of work.
        set_current(child_of(mail.traceparent))
        try:
            # Rendering is inside the try, not before it. A payload missing a
            # field raises, and an exception escaping here would fail the whole
            # handler, roll the transaction back, and leave the row `pending`
            # with its original next_attempt_at -- so the next pass would claim
            # the same row first and die identically. One unrenderable row
            # would block every other mail forever. The two-way failure split
            # already has a name for this: it is permanent, and it belongs in
            # the same branch as a rejected recipient.
            message = build_message(mail.payload)
            await asyncio.to_thread(deliver, message)
        except (KeyError, TypeError, ValueError) as exc:
            await outbox_store.mark_failed(
                conn, mail.id, f"unrenderable payload: {type(exc).__name__}: {exc}", permanent=True
            )
            result = _bump(result, permanent=1)
            log.error(
                "mail payload could not be rendered",
                extra={"outbox_id": mail.id, "error": str(exc)},
            )
            continue
        except PermanentSendError as exc:
            await outbox_store.mark_failed(conn, mail.id, str(exc), permanent=True)
            result = _bump(result, permanent=1)
            log.error(
                "mail permanently rejected",
                extra={"outbox_id": mail.id, "error": str(exc)},
            )
            continue
        except (OSError, smtplib.SMTPException) as exc:
            state = await outbox_store.mark_failed(conn, mail.id, f"{type(exc).__name__}: {exc}")
            result = _bump(result, **{"abandoned" if state == "abandoned" else "retried": 1})
            log.warning(
                "mail send failed",
                extra={"outbox_id": mail.id, "state": state, "error": str(exc)},
            )
            continue

        await outbox_store.mark_sent(conn, mail.id)
        result = _bump(result, sent=1)
        log.info(
            "mail sent",
            extra={"outbox_id": mail.id, "to": message["To"], "subject": message["Subject"]},
        )

    # Back to this job's own trace, so the runner's "job done" line is not
    # attributed to whichever mail happened to be last in the batch.
    set_current(own_trace)
    return result


def build_message(payload: dict) -> EmailMessage:
    """Render one outbox payload into a message.

    `rendered` is complete at write time and is sent on its own if the narrative
    never arrives. `narrative_status` is checked rather than the narrative's
    presence, because an empty string and a failed generation are different
    things and only the status can tell them apart.

    ## `narrative_fallback`, and why it is a payload key rather than a rule here

    An alert mail is complete without its paragraph -- the template already states
    the symbol, the price, the drawdown and the threshold -- so the absence is
    silent by design, and a sentence apologising for it would be noise on the one
    channel this project is most careful about.

    A report mail is not. Block 07 section 2.6 requires the mail to go out anyway
    when the narrative never arrived, and to say so: `facts_ready` is a state with
    a user-visible form, and a reader who cannot tell "there is no analysis" from
    "the analysis says nothing" has been told the wrong thing. So the sentence
    travels in the payload, written by whoever knew it would be wanted, and this
    function stays a renderer. Alerts set no such key and their bytes do not move.

    **The branch is reached on `pending` as well as on `failed` and `skipped`**,
    and `pending` is the likeliest of the three: a narrative job that went `dead`,
    was never dequeued, or ran while the worker was down leaves the status exactly
    as the enqueuer wrote it. A fallback that only fired on a status somebody
    remembered to set would be absent in every case where nobody was there to set
    one.
    """
    settings = get_settings()
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = payload["to"]
    message["Subject"] = payload["subject"]

    body = payload["rendered"]
    if payload.get("narrative_status") == "ready" and payload.get("narrative"):
        body = f"{body}\n\n{payload['narrative']}"
    elif payload.get("narrative_fallback"):
        body = f"{body}\n\n{payload['narrative_fallback']}"
    message.set_content(body)
    return message


def _bump(result: SendResult, **deltas: int) -> SendResult:
    return SendResult(
        **{
            field: getattr(result, field) + deltas.get(field, 0)
            for field in ("claimed", "sent", "retried", "abandoned", "permanent")
        }
    )
