"use client";

import { useEffect, useState } from "react";

import {
  pendingOverdue,
  queuedForSeconds,
  sustainRemainingSeconds,
} from "../../lib/alerts-view";
import type { AlertRow } from "../../lib/alerts-view";
import { type Messages, type Translate, makeTranslate } from "../../lib/i18n";
import { ageParts } from "../../lib/money";

/**
 * The two figures on this page that are genuinely live: the sustain countdown and how long
 * a notification has been queued.
 *
 * ## Two things cross this boundary and neither is obvious
 *
 * `messages` rather than a `Translate`, because a **function** cannot be passed to a client
 * component -- `ChatClient`'s call site says so in as many words and these took one anyway,
 * and the page 500'd. And `LIVE_DURATION_KEYS` lives in `lib/alerts-view.ts` rather than here,
 * because a server component importing a non-component value from a `"use client"` module gets
 * a client **reference**, not the value: iterating it threw "keys is not iterable". Two
 * distinct defects in one seam, one of them introduced by the fix for the other, and neither
 * visible to the build, the types, eslint or 276 unit tests -- all of which stop at the module
 * boundary rather than the render.
 *
 * ## Why this is the page's only client component, decided rather than drifted into
 *
 * `/` and `/holdings` ship **zero** client JavaScript and that is a stated property. This
 * page cannot: `page-alerts.md` asks for a "live countdown of the sustain window" and, in
 * criterion 4, for the queued window to read with "the elapsed count". Both are numbers
 * that change without anything on the server changing, so a server render can only ever
 * state them as of the render -- and a countdown frozen at 43 seconds is worse than no
 * countdown, because it looks like a stalled machine rather than a stale page.
 *
 * So it is one island, deliberately small, and it is **progressive**: the server renders the
 * correct value as `initial`, React hydrates and starts ticking, and with JavaScript off the
 * figure is still right at the moment the page was served. Nothing else on the page depends
 * on hydration.
 *
 * ## The arithmetic is not here
 *
 * `sustainRemainingSeconds` and `queuedForSeconds` are pure functions in
 * `lib/alerts-view.ts` that take `now` as a parameter. This component owns the clock and
 * nothing else -- which is the whole reason the countdown's edge cases (a deadline that has
 * passed, a notification that has been sent, a state with no window running) are testable at
 * all. `vitest.config.ts` is node-only, so a decision made in here is a decision no test can
 * reach, and that has cost this project three separate defects.
 *
 * The deadline itself comes off the wire. `services/alerts` computes it from
 * `condition_met_since` plus the rule's `sustain_seconds`, so this subtracts rather than
 * derives -- the `price_age_seconds` rule: a figure a renderer needs is the value the
 * backend already decided from.
 */
export function SustainCountdown({ row, messages }: { row: AlertRow; messages: Messages }) {
  const t = makeTranslate(messages);
  const now = useTick(1000);
  const remaining = sustainRemainingSeconds(row, now);
  if (remaining === null) return null;

  // Not a stall, and worth a sentence. Evaluation is discrete -- once a minute -- so up to a
  // minute of "0s left" is the design rather than a hang. A countdown sitting at zero with
  // nothing said is exactly the class of thing `page-alerts.md` insists on explaining.
  if (pendingOverdue(row, now)) {
    return <p className="label mt-1">{t("alerts.sustain.elapsed")}</p>;
  }
  return (
    <p className="label mt-1">
      {t("alerts.sustain.remaining", { age: durationLabel(remaining, t) })}
    </p>
  );
}

/**
 * Criterion 4: the row reads `notification queued` for the full window, with the elapsed
 * count.
 *
 * The window is real and its length is exact: `store/outbox.NARRATIVE_WINDOW` is 20 seconds
 * and `enqueue` writes `next_attempt_at = now() + NARRATIVE_WINDOW`, so the row is
 * deliberately not due when it is created. On top sits up to the half-minute bucket the
 * `send_outbox` job runs on, which is why the observed silence is 20 to 50 seconds and why
 * showing nothing here reads as a mail that was never queued.
 */
export function QueuedFor({ row, messages }: { row: AlertRow; messages: Messages }) {
  const t = makeTranslate(messages);
  const now = useTick(1000);
  const seconds = queuedForSeconds(row, now);
  if (seconds === null) return null;
  return <span>{t("alerts.notification.queued_for", { age: durationLabel(seconds, t) })}</span>;
}

/**
 * The same `ageParts` split every other duration in the product goes through.
 *
 * The magnitude comes out of `lib/money.ts` and the wording out of the catalogue, because
 * `"43s"` has no Chinese form that is a translation of the English string. Reusing it here
 * rather than formatting inline is also what keeps a countdown and a price age from
 * describing the same number two different ways.
 */
function durationLabel(seconds: number, t: Translate): string {
  const parts = ageParts(seconds);
  // `ageParts` returns null only for a negative or non-finite input, and both callers clamp
  // at zero, so this is unreachable. Rendering "0s" rather than nothing is still the right
  // fallback: an empty span inside a sentence would leave the sentence ungrammatical.
  if (parts === null) return t("token.age.s", { n: 0 });
  return t(`token.age.${parts.unit}`, { n: parts.n });
}

/**
 * A clock, and the only piece of state on this page.
 *
 * `Date.now()` on every tick rather than accumulating an offset: a tab that was backgrounded
 * gets throttled to one tick a minute or stopped altogether, so a counter that added a
 * second per tick would drift behind wall-clock time and then jump. Reading the clock is
 * always right and costs nothing.
 *
 * The initial value is `Date.now()` at first render, which on the server is the render time
 * and in the browser is the hydration time. They differ by the network, which is why the
 * first paint may be a second out and why nothing here is a figure anybody reconciles.
 */
function useTick(intervalMs: number): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(id);
  }, [intervalMs]);
  return now;
}
