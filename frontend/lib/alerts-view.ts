import type { components } from "./api-types";
import { scopeHref } from "./board";
import { secondsSince, secondsUntil } from "./money";

/**
 * Every decision `/alerts` makes, as values a test can read. Pure functions rather than
 * JSX, because `vitest.config.ts` is node-only.
 *
 * This page has the product's highest density of states and the most opportunities to
 * make an absence look like a verdict.
 *
 * **The eight chip treatments are a value, not eight class strings in a component.**
 * They have to be distinguishable with colour removed entirely, which is not a question
 * `scripts/measure_layout.py` can answer -- it reports geometry. So `CHIP_TREATMENTS` is
 * the table, `tests/alerts-view.test.ts` asserts the eight are pairwise distinct and that
 * none names a direction-of-money token, and the component renders from it. A prose
 * invariant would rot at the first treatment added.
 */

export type Alerts = components["schemas"]["AlertsOut"];
export type AlertRow = components["schemas"]["AlertRowOut"];
export type AlertDetail = components["schemas"]["AlertDetailOut"];
export type AlertEvent = components["schemas"]["AlertEventOut"];

/**
 * The eight chips. Six engine states plus two absences that are not states at all.
 *
 * `no_evaluator` and `never_evaluated` are separate because they are two different waits:
 * one waits for somebody to write code, the other waits for the next evaluation. Merging
 * them would tell a reader to go and implement a module for a rule that is simply new.
 */
export type ChipKind =
  | "OK"
  | "PENDING"
  | "FIRING"
  | "ACKED"
  | "RESOLVED"
  | "INSUFFICIENT_DATA"
  | "no_evaluator"
  | "never_evaluated";

export const CHIP_KINDS: readonly ChipKind[] = [
  "OK",
  "PENDING",
  "FIRING",
  "ACKED",
  "RESOLVED",
  "INSUFFICIENT_DATA",
  "no_evaluator",
  "never_evaluated",
];

/**
 * One treatment per chip, described on axes that survive a greyscale conversion.
 *
 * `glyphKey` names a character rather than an icon so a screen reader gets something,
 * `border` plus `fill` are the two structural axes: `page-alerts.md` puts
 * `INSUFFICIENT_DATA` on a dashed border deliberately off the fill scale, and Unit 18
 * added `never_evaluated` on a **dotted** one so the two do not read alike.
 *
 * No entry may name `--fg-up` or `--fg-down`. Section 2 of the brief reserves hue for the
 * direction of money, and an alert state is not a direction of money -- it is a state
 * machine's position, which is why every distinction here is structural.
 */
export type ChipTreatment = {
  /** Tailwind classes. Neutral inks only; the test asserts no money token appears. */
  className: string;
  /**
   * Catalogue key for a character that differs per chip, so the shape carries meaning
   * with no colour at all -- and text rather than an icon, so a screen reader gets it.
   *
   * A key rather than the character itself because `scripts/check_ascii_source.py` scans
   * this directory and `frontend/messages/` is the one place non-ASCII belongs. The
   * alternative was a `\uXXXX` escape, which would have been the gate's letter without
   * its point: a glyph is text on a screen, so it is a UI string.
   */
  glyphKey: string;
  /** Catalogue key for the visible label. */
  labelKey: string;
};

export const CHIP_TREATMENTS: Record<ChipKind, ChipTreatment> = {
  // Pale fill, hollow glyph, lowest weight: the quiet end of the scale.
  OK: {
    className: "border border-border bg-surface text-fg-muted",
    glyphKey: "alerts.glyph.OK",
    labelKey: "alerts.state.OK",
  },
  // Mid fill, half glyph. The countdown lives beside it, not in it.
  PENDING: {
    className: "border border-control-edge bg-surface-raised text-fg font-medium",
    glyphKey: "alerts.glyph.PENDING",
    labelKey: "alerts.state.PENDING",
  },
  // Ink inversion, and the highest-contrast element on the page. Not a hue: the
  // background is the foreground ink, so it survives greyscale as pure contrast.
  FIRING: {
    className: "border border-fg bg-fg text-page font-semibold",
    glyphKey: "alerts.glyph.FIRING",
    labelKey: "alerts.state.FIRING",
  },
  // The inverted block becomes an outline of the same shape: same glyph weight, same
  // border, no fill. That pairing is what says "this is the firing you already answered".
  ACKED: {
    className: "border border-fg bg-transparent text-fg font-semibold",
    glyphKey: "alerts.glyph.ACKED",
    labelKey: "alerts.state.ACKED",
  },
  // Pale fill, struck glyph.
  RESOLVED: {
    className: "border border-border bg-surface text-fg-muted",
    glyphKey: "alerts.glyph.RESOLVED",
    labelKey: "alerts.state.RESOLVED",
  },
  // Dashed, no fill: deliberately off the same scale, because this is not a position on
  // the OK..FIRING axis at all. It is the machine frozen.
  INSUFFICIENT_DATA: {
    className: "border border-dashed border-control-edge bg-transparent text-fg-muted",
    glyphKey: "alerts.glyph.INSUFFICIENT_DATA",
    labelKey: "alerts.state.INSUFFICIENT_DATA",
  },
  // Dashed plus a wrench. One visual, three labels -- see `capabilityLabelKey`.
  no_evaluator: {
    className: "border border-dashed border-control-edge bg-transparent text-fg-muted",
    glyphKey: "alerts.glyph.no_evaluator",
    labelKey: "alerts.chip.no_evaluator",
  },
  // Dotted rather than dashed, so it does not read as the wrench above.
  never_evaluated: {
    className: "border border-dotted border-control-edge bg-transparent text-fg-muted",
    glyphKey: "alerts.glyph.never_evaluated",
    labelKey: "alerts.chip.never_evaluated",
  },
};

/**
 * Which chip a row wears. **Capability first, state second**, and that order is
 * load-bearing.
 *
 * The obvious reading is that a rule with no evaluator can have no state row, so the
 * order never matters. That holds for an *edit* -- a new version is a new
 * `alert_rule.id`, so a new state key -- and it does not hold for a **code** change:
 * shrinking `EVALUATED_REFERENCES`, or an exchange dropping out of
 * `market_clock.is_continuous`, turns an evaluated pair into a refused one with its row
 * intact and its id unchanged. Reading the state there would show a state nothing maintains, and
 * `FIRING` is the worst possible thing to show for a rule that is no longer evaluated.
 *
 * `state === null` is **not** `OK`. That is this codebase's oldest invariant pointed at a
 * chip: "nothing is wrong" and "nothing has looked" are opposite answers to the same
 * question, and the reassuring one is the wrong default.
 */
export function chipKind(row: AlertRow): ChipKind {
  if (row.capability !== "evaluated") return "no_evaluator";
  if (row.state === null) return "never_evaluated";
  if (isChipState(row.state)) return row.state;
  // A state the wire carries and this build does not know. Treated as never-evaluated
  // rather than guessed at, because every other answer would assert a position on the
  // machine that this code cannot read.
  return "never_evaluated";
}

function isChipState(state: string): state is ChipKind {
  return (CHIP_KINDS as readonly string[]).includes(state);
}

/**
 * The five no-evaluator labels. One treatment, five sentences, five fixes.
 *
 * `page-alerts.md`'s original list put a rule *type* and a *reference* under one label,
 * so two things needing entirely different work read identically.
 *
 * `no_metric_evaluator` arrived with Unit 27 and is the sibling of
 * `no_reference_evaluator`, not a duplicate of it: a portfolio-scoped rule names a
 * metric where an instrument-scoped one names a reference. Its live cases are
 * `beta_vs_benchmark` and `benchmark_sigma_percentile`, and what makes it a separate
 * sentence is that its fix is not collectable work -- there is no benchmark series
 * because `SPY` has no bar alias, so waiting achieves nothing.
 *
 * The last two are the pair most likely to be re-merged by somebody tidying up, and they
 * are the furthest apart in practice. `reference_needs_clock` means this venue has no
 * captured trading calendar and no amount of re-running produces one -- XSHE is the live
 * case. `no_calendar_for_day` means the capture exists and has reached its horizon, which
 * is fixed by running `scripts/capture_exchange_calendar.py` again and committing the
 * result. One is a gap in what was captured, the other is a capture that expired.
 */
export const CAPABILITY_KEYS: Record<string, string> = {
  no_type_evaluator: "alerts.capability.no_type_evaluator",
  no_reference_evaluator: "alerts.capability.no_reference_evaluator",
  no_metric_evaluator: "alerts.capability.no_metric_evaluator",
  reference_needs_clock: "alerts.capability.reference_needs_clock",
  no_calendar_for_day: "alerts.capability.no_calendar_for_day",
  // Not a `capability` member on the backend: `evaluability` returns it and `capability`
  // cannot, because it is about a column rather than about what the codebase has
  // written. It arrives in the same wire field, so it is keyed here beside the other
  // five -- and the fallback below is what would have swallowed it silently.
  instrument_inactive: "alerts.capability.instrument_inactive",
};

export function capabilityLabelKey(row: AlertRow): string | null {
  if (row.capability === "evaluated") return null;
  return CAPABILITY_KEYS[row.capability] ?? "alerts.capability.unknown";
}

/**
 * The rule type, as a phrase rather than a wire token.
 *
 * `page-alerts.md` puts the type on every row, and the four are not interchangeable: a
 * drawdown threshold is a percentage, a volatility one is a z-score, and a portfolio
 * metric is a bare number. A reader who cannot tell them apart cannot read the threshold
 * beside them.
 */
export const RULE_TYPE_KEYS: Record<string, string> = {
  drawdown_from_ref: "alerts.type.drawdown_from_ref",
  vol_normalized_drop: "alerts.type.vol_normalized_drop",
  limit_proximity: "alerts.type.limit_proximity",
  metric_threshold: "alerts.type.metric_threshold",
};

export function ruleTypeKey(row: AlertRow): string {
  if (row.rule_type === null) return "alerts.type.unreadable";
  return RULE_TYPE_KEYS[row.rule_type] ?? "alerts.type.unknown";
}

/**
 * The reference, and it is **not** an implementation detail.
 *
 * The spec says so outright, and the reason is that the two implemented references answer
 * different questions: `prev_close` reads the last daily bar before today, `day_open`
 * reads the first minute bar of the UTC day. A drawdown of 5% from one is not a drawdown
 * of 5% from the other, and a reader comparing two rules has no way to know that unless
 * the row says which.
 *
 * `null` is two different things and they get two different labels. A rule type with no
 * reference concept -- `vol_normalized_drop` has no `ref` field at all -- is not the same
 * as a `drawdown_from_ref` whose reference failed to read, and an em dash for both would
 * make the first look broken.
 */
export const REFERENCE_KEYS: Record<string, string> = {
  prev_close: "alerts.reference.prev_close",
  day_open: "alerts.reference.day_open",
  cost_basis: "alerts.reference.cost_basis",
  trailing_high_n: "alerts.reference.trailing_high_n",
};

export function referenceKey(row: AlertRow): string | null {
  if (row.reference === null) {
    // Only `drawdown_from_ref` has a reference. For anything else there is nothing
    // missing, so the cell is genuinely empty rather than unavailable.
    return row.rule_type === "drawdown_from_ref" ? "alerts.reference.unreadable" : null;
  }
  return REFERENCE_KEYS[row.reference] ?? "alerts.reference.unknown";
}

/**
 * The snapshot subscript, criterion 2. `insufficient / was OK`.
 *
 * Without it a provider blip looks like a reset: the chip says the machine is frozen and
 * says nothing about what it was doing when it froze, so a `PENDING` timer that is still
 * running reads as gone.
 */
export function snapshotState(row: AlertRow): string | null {
  if (row.state !== "INSUFFICIENT_DATA") return null;
  return row.state_before_insufficient;
}

/**
 * Whether this row can be acknowledged, criterion 8's precondition.
 *
 * Two states, not one, and the second is the one the seeded development rule spends most
 * of its life in: an alert that fired and then went blind still carries `FIRING` in its
 * snapshot, and on recovery it returns there and renotifies. Hiding the button would take
 * it away from somebody who has just been mailed about a real firing.
 *
 * `domain/alert_engine.acknowledge` is the authority; this must agree with it, and the
 * test asserts the pairing rather than restating the rule.
 */
export function canAcknowledge(row: AlertRow): boolean {
  if (row.capability !== "evaluated") return false;
  if (row.state === "FIRING") return true;
  return row.state === "INSUFFICIENT_DATA" && row.state_before_insufficient === "FIRING";
}

/** The ack's four outcomes, so a redirect can say what happened. */
export const ACK_OUTCOMES = [
  "acknowledged",
  "already_acknowledged",
  "not_firing",
  "unknown_rule",
  "not_paired_with_symbol",
] as const;
export type AckOutcome = (typeof ACK_OUTCOMES)[number];

export function ackOutcomeKey(outcome: string): string {
  return (ACK_OUTCOMES as readonly string[]).includes(outcome)
    ? `alerts.ack.${outcome}`
    : "alerts.ack.unknown";
}

/**
 * `outbox.state`, unmapped. Four values, four renderings, criterion 4.
 *
 * A boolean would lose the two a reader most needs: `failed` and `abandoned` mean the mail
 * will not arrive, which looks exactly like `pending` if the only question asked is "has
 * it been sent". That is missing-is-not-zero applied to a queue.
 */
export const NOTIFICATION_KEYS: Record<string, string> = {
  pending: "alerts.notification.pending",
  sent: "alerts.notification.sent",
  failed: "alerts.notification.failed",
  abandoned: "alerts.notification.abandoned",
};

export function notificationKey(row: AlertRow): string | null {
  if (row.notification === null) return null;
  return NOTIFICATION_KEYS[row.notification] ?? "alerts.notification.unknown";
}

/**
 * Criterion 5: a resolved rule states that nothing more happens until the day rolls over.
 *
 * That is the transition table rather than a stall -- `RESOLVED` has exactly one exit and
 * it is the trading day changing -- and without saying so on the row it reads as an alert
 * that has got stuck.
 */
export function saysNoFurtherEvaluation(row: AlertRow): boolean {
  return chipKind(row) === "RESOLVED";
}

/**
 * Attention first, always, regardless of any sort the reader chose.
 *
 * `page-alerts.md` states it unconditionally, which is why it is a fixed comparator here
 * rather than a URL parameter like the holdings sort. The three bands are three different
 * demands on a reader: **act** (a firing, or one about to fire), **fix** (the machine
 * cannot see, or nothing is evaluating this), and **nothing**.
 *
 * `ACKED` sits in the third band deliberately. It is still firing, and the reader has
 * already said so; pinning it to the top would make acknowledging change nothing about
 * the page, which is the one thing the button has to do.
 */
const ATTENTION_RANK: Record<ChipKind, number> = {
  FIRING: 0,
  PENDING: 1,
  INSUFFICIENT_DATA: 2,
  no_evaluator: 3,
  never_evaluated: 4,
  ACKED: 5,
  RESOLVED: 6,
  OK: 7,
};

export function attentionRank(row: AlertRow): number {
  return ATTENTION_RANK[chipKind(row)];
}

/**
 * The list order. Attention, then symbol, then rule key.
 *
 * A portfolio-scoped row has no symbol and sorts after the instrument rows within its
 * band, matching what the backend already does -- so the two orderings agree on
 * everything except the band, which is the only thing this adds.
 */
export function compareAlerts(a: AlertRow, b: AlertRow): number {
  const byAttention = attentionRank(a) - attentionRank(b);
  if (byAttention !== 0) return byAttention;
  // An explicit branch rather than a high sort key. Defaulting the absent symbol to a
  // character that happens to sort last is the sentinel-compared-as-a-value shape this
  // project has paid for twice, in Python and in Lua: the absence has to be tested, not
  // given a value that reads like one. It also breaks on a symbol that contains it.
  if ((a.symbol === null) !== (b.symbol === null)) return a.symbol === null ? 1 : -1;
  if (a.symbol !== null && b.symbol !== null && a.symbol !== b.symbol) {
    return a.symbol < b.symbol ? -1 : 1;
  }
  return a.rule_key < b.rule_key ? -1 : a.rule_key > b.rule_key ? 1 : 0;
}

export function sortedAlerts(alerts: AlertRow[]): AlertRow[] {
  return [...alerts].sort(compareAlerts);
}

/**
 * How many rows need acting on, for the header count.
 *
 * The first two bands only. A rule with no evaluator needs a developer, not a reader, so
 * counting it here would put a number in front of somebody who cannot act on it.
 */
export function actionableCount(alerts: AlertRow[]): number {
  return alerts.filter((row) => attentionRank(row) <= 1).length;
}

/**
 * The copy each client island reads, so the server can pick exactly it and no more.
 *
 * Here rather than beside the components, and that placement is the fix for a second defect
 * in the same seam. A `"use client"` module's exports are **client references** on the server,
 * not values -- so a server component importing `LIVE_DURATION_KEYS` from the island received
 * a proxy and iterating it threw "keys is not iterable". A server component may import a
 * *component* from a client module and nothing else, which is narrower than the rule the first
 * fix was written to.
 *
 * Listing the keys rather than handing over `catalogue(locale)` keeps the boundary honest: 291
 * strings would cross and the props would stop saying which copy each island actually uses. A
 * key missing from a list renders as itself on the page, which is visible and greppable.
 */
export const LIVE_DURATION_KEYS = [
  "alerts.sustain.remaining",
  "alerts.sustain.elapsed",
  "alerts.notification.queued_for",
  "token.age.s",
  "token.age.m",
  "token.age.h",
  "token.age.d",
] as const;

export const TRACE_KEYS = [
  "alerts.trace.label",
  "alerts.trace.copy",
  "alerts.trace.copied",
] as const;

/**
 * Which alert the URL has selected, if any.
 *
 * A discriminated union rather than a symbol that may be null, and the discriminant
 * is the whole point. An instrument-scoped alert is identified by the (rule, symbol)
 * **pair**; a portfolio-scoped one is identified by the rule alone, because there is
 * no instrument for the pair's second half. Writing the second as
 * `{ rule, symbol: null }` would make "no instrument" a value in the space of
 * symbols -- and every consumer would then have to remember that null means
 * portfolio rather than missing, which is the sentinel hazard this project has paid
 * for twice.
 *
 * So the two shapes are told apart by `scope`, and a consumer that forgets to
 * handle one gets a type error rather than a silently wrong lookup.
 */
export type Selection =
  | { scope: "instrument"; rule: string; symbol: string }
  | { scope: "portfolio"; rule: string }
  | null;

/**
 * Read the selection out of the URL. `?rule=` plus `?symbol=`, or `?rule=` plus
 * `?scope=portfolio`.
 *
 * A `rule` with no `symbol` used to be no selection at all, on the reasoning that
 * the identity is the pair and half a selection is not one. That was right while a
 * portfolio-scoped rule could not be selected: `metric_threshold` had no evaluator,
 * so the row existed and pointed nowhere. Unit 27 gave it one, and a row that can
 * fire and cannot be opened is a row nobody can acknowledge.
 *
 * It still is not read as "the portfolio one" by omission. The scope is stated
 * explicitly, so a truncated URL carrying only `?rule=` is still no selection --
 * an absence must be written down to count, never fallen into.
 *
 * Unlike `parseRange`, an unknown selection is passed **through** rather than
 * dropped: the detail read answers with `unknown_rule` or `not_paired_with_symbol`,
 * which are sentences a reader who hand-edited a URL should see. Same asymmetry as
 * `parseSymbol` -- a preference may be silently defaulted, a subject may not.
 */
export function parseSelection(
  rule: string | string[] | undefined,
  symbol: string | string[] | undefined,
  scope?: string | string[] | undefined,
): Selection {
  const one = (value: string | string[] | undefined): string | null =>
    typeof value === "string" && value.length > 0 ? value : null;
  const r = one(rule);
  if (r === null) return null;
  const s = one(symbol);
  if (s !== null) return { scope: "instrument", rule: r, symbol: s };
  if (one(scope) === "portfolio") return { scope: "portfolio", rule: r };
  return null;
}

/**
 * The href that selects one row, carrying the scope.
 *
 * Through `scopeHref`, because losing `?account=` on a round trip silently changes what
 * the figures are about -- the rule the nav rail and the holdings sort already follow.
 *
 * A portfolio row used to land back on the bare list here, which was this page's
 * honest way of saying it could not be opened. It carries `scope=portfolio` now.
 */
export function alertHref(row: AlertRow, accountId: number | null): string {
  const query =
    row.symbol === null
      ? new URLSearchParams({ rule: row.rule_key, scope: "portfolio" })
      : new URLSearchParams({ rule: row.rule_key, symbol: row.symbol });
  const base = scopeHref("/alerts", accountId);
  return `${base}${base.includes("?") ? "&" : "?"}${query.toString()}`;
}

/** Back to the list, keeping the scope and dropping only the selection. */
export function listHref(accountId: number | null): string {
  return scopeHref("/alerts", accountId);
}

/**
 * Whether a row is the selected one.
 *
 * The comparison is per shape, and the shapes never match each other: a portfolio
 * row cannot be selected by a symbol and an instrument row cannot be selected by
 * the rule alone. Were the second half of the pair ignored for a portfolio row, one
 * rule's instrument rows would all light up when its portfolio row was selected --
 * which is the same class of error as `events_for` needing
 * `IS NOT DISTINCT FROM` rather than `=`.
 *
 * The symbol is compared case-insensitively, because the backend echoes the
 * canonical spelling and a hand-typed URL may not.
 */
export function isSelected(row: AlertRow, selection: Selection): boolean {
  if (selection === null) return false;
  if (row.symbol === null) {
    return selection.scope === "portfolio" && row.rule_key === selection.rule;
  }
  return (
    selection.scope === "instrument" &&
    row.rule_key === selection.rule &&
    row.symbol.toUpperCase() === selection.symbol.toUpperCase()
  );
}

/**
 * A portfolio-scoped row's stand-in for a symbol.
 *
 * It has none, and both obvious fallbacks are wrong: a blank cell reads as a lookup that
 * failed, and the rule key in the symbol column reads as a symbol. So it gets its own
 * token and its own catalogue key -- criterion 10, added by Unit 18 after this exact
 * decision was about to become a `??` in JSX.
 */
export function subjectKey(row: AlertRow): string | null {
  return row.symbol === null ? "alerts.subject.portfolio" : null;
}

/**
 * Which account a rule is about, as three answers rather than a string that may be empty.
 *
 * `none` is a portfolio-scoped rule: it spans every account, so there is nothing to name
 * and the row already says so through `subjectKey`. `unresolved` is an `account_id` the
 * server could not put a name to -- an account deleted out from under a rule -- and it is
 * emphatically **not** `none`. Collapsing the two would render a broken reference as the
 * widest possible claim, that the rule watches everything, which is the reading a reader
 * has no way to question.
 *
 * The server sends both fields for this reason and the page must not recompute either.
 */
export type AccountLabel =
  | { kind: "none" }
  | { kind: "named"; name: string }
  | { kind: "unresolved"; messageKey: string };

export function accountLabel(row: AlertRow): AccountLabel {
  if (row.account_id === null) return { kind: "none" };
  if (row.account_name === null) {
    return { kind: "unresolved", messageKey: "alerts.account.unresolved" };
  }
  return { kind: "named", name: row.account_name };
}

/**
 * A count that is genuinely absent versus genuinely zero.
 *
 * `fired_today` is `null` for a pair with no state row and `0` for one that has been
 * evaluated and has not fired. `{row.fired_today}` renders nothing for the first and "0"
 * for the second, so the distinction survives by accident in one direction and is lost in
 * the other -- an em dash is not the same claim as a zero.
 */
export function firedTodayLabel(row: AlertRow): { key: string; count?: number } {
  if (row.fired_today === null) return { key: "alerts.fired.unknown" };
  return { key: "alerts.fired.count", count: row.fired_today };
}

/**
 * Seconds left on the sustain window at a given instant, or null if there is none.
 *
 * The **deadline** comes off the wire -- `services/alerts` computes it from
 * `condition_met_since` plus the rule's `sustain_seconds` -- so this only subtracts. That
 * is the `price_age_seconds` rule: a figure a renderer needs is the value the backend
 * already decided from, never a second derivation.
 *
 * `now` is a parameter rather than a `Date.now()` call, which is the whole reason this is
 * testable: the ticking belongs to a client island and the arithmetic belongs here.
 * Clamped at zero, because a negative countdown is not a countdown -- it means the window
 * elapsed and the next evaluation has not run yet, which `pendingOverdue` answers.
 */
export function sustainRemainingSeconds(row: AlertRow, now: number): number | null {
  if (row.sustain_deadline === null) return null;
  if (chipKind(row) !== "PENDING") return null;
  const remaining = secondsUntil(row.sustain_deadline, now);
  if (remaining === null) return null;
  return Math.max(0, remaining);
}

/**
 * The sustain window has elapsed and the state has not moved.
 *
 * Not a bug and not a stall: evaluation is discrete, once a minute, so up to a minute of
 * "0s remaining" is the design. Saying nothing here would leave a countdown sitting at
 * zero, which reads as broken -- the same class of confusion as the three behaviours
 * `page-alerts.md` insists on explaining.
 */
export function pendingOverdue(row: AlertRow, now: number): boolean {
  return sustainRemainingSeconds(row, now) === 0;
}

/**
 * Seconds a notification has been queued, for criterion 4's elapsed count.
 *
 * Only while `pending`. Once it is sent the elapsed count is not the interesting figure --
 * `notification_sent_at` is -- and for `failed` or `abandoned` a rising counter would
 * imply something is still trying.
 */
export function queuedForSeconds(row: AlertRow, now: number): number | null {
  if (row.notification !== "pending" || row.notification_queued_at === null) return null;
  const elapsed = secondsSince(row.notification_queued_at, now);
  if (elapsed === null) return null;
  // Clamped, unlike the parse. A clock skew between the API's host and the browser can put
  // `created_at` in the future by a second or two, and "queued -2s ago" is worse than "0s".
  return Math.max(0, elapsed);
}

/**
 * Writing a rule: the two vocabularies, and the options a form may offer.
 *
 * Mirrored by hand from `services/alerts.RULE_CREATE_OUTCOMES`,
 * `RULE_RETIRE_OUTCOMES` and `domain/alert_rules`, because `openapi.json` types
 * `outcome` as a bare `string` -- a closed set on the wire is still a string to a
 * generator. `frontend/tests/alerts-view.test.ts` pins every member against both
 * message catalogues, which is what makes the copy a hand-written list cannot.
 *
 * The two sets share nothing on purpose. Creating and retiring fail in different ways,
 * and one vocabulary would offer `invalid_threshold` to a button that carries no
 * threshold -- the same split `CREATE_OUTCOMES` and `DEACTIVATE_OUTCOMES` make.
 */
export const RULE_CREATE_OUTCOMES = [
  "created",
  "already_exists",
  "unknown_account",
  "invalid_name",
  "unknown_type",
  "unknown_reference",
  "unknown_metric",
  "unknown_comparator",
  "invalid_threshold",
  "invalid_sustain",
  "account_required",
  "account_forbidden",
] as const;
export type RuleCreateOutcome = (typeof RULE_CREATE_OUTCOMES)[number];

export const RULE_RETIRE_OUTCOMES = ["retired", "unknown_rule"] as const;
export type RuleRetireOutcome = (typeof RULE_RETIRE_OUTCOMES)[number];

export function ruleOutcomeKey(outcome: string): string {
  const known: readonly string[] = [...RULE_CREATE_OUTCOMES, ...RULE_RETIRE_OUTCOMES];
  return known.includes(outcome) ? `alerts.rule.outcome.${outcome}` : "alerts.rule.outcome.unknown";
}

/**
 * What the form may offer, which is exactly what can be evaluated.
 *
 * Not the four types `schemas/alert_rule.v2.json` admits and not the eight metrics: a
 * rule the engine skips every minute would render on this page as one being watched,
 * which is `INSUFFICIENT_DATA`-is-not-`OK` with somebody's intent behind it. The backend
 * refuses the rest with its own token, so this list is what a reader is shown rather
 * than the only thing enforced.
 */
export const CREATABLE_RULE_TYPES = ["drawdown_from_ref", "metric_threshold"] as const;
export const CREATABLE_REFERENCES = ["prev_close", "day_open", "cost_basis"] as const;
export const CREATABLE_METRICS = [
  "avg_pairwise_corr",
  "es95_1d",
  "hhi",
  "portfolio_sigma_ann",
  "top1_weight",
  "var95_1d",
] as const;
export const RULE_COMPARATORS = ["gt", "gte", "lt", "lte"] as const;

/**
 * Which metrics a reader types as a percentage, mirroring
 * `domain/alert_rules.METRIC_IS_PERCENT`.
 *
 * The form's unit must be the unit the page and the mail print, or somebody writes 0.13
 * meaning 13% and gets a rule that fires at 13 basis points. This decides only the
 * suffix beside the input; the backend converts, and it is the one that has to be right.
 */
export const METRIC_IS_PERCENT: Record<string, boolean> = {
  avg_pairwise_corr: false,
  es95_1d: true,
  hhi: false,
  portfolio_sigma_ann: true,
  top1_weight: true,
  var95_1d: true,
};

/** Whether a rule of this type is about one account rather than the whole portfolio. */
export function fansOutOverInstruments(ruleType: string): boolean {
  return ruleType !== "metric_threshold";
}

/**
 * The threshold a drawdown rule's field starts on, or `null` for an empty field.
 *
 * The one consumer of the numeric `risk_tolerance`, and the reason it is a number at
 * all: a preference nothing reads is a preference nothing can be wrong about. Somebody
 * who has said they can hold through a 25% fall opens this form with 25 in the box.
 *
 * **Attributable tiers only**, which is `domain/preferences.ATTRIBUTABLE` reaching a
 * third surface -- the prompt, the verifier's whitelist, and now a form default. The
 * reason carries over unchanged: a `default_unseen` 20 is a number this system invented
 * so something could always be read, and putting it in a field is inviting somebody to
 * accept it and turning "we made this up" into "you chose it". An empty field is the
 * honest starting point for a preference nobody has set.
 *
 * A string, not a number: `lib/money.ts` is the only module that holds one, and this is
 * a control's `defaultValue` on the way to an `<input>`.
 *
 * Portfolio-scoped rules get nothing. Their threshold is a metric's own unit -- a bare
 * ratio for two of the six -- and 25 in an HHI field is a rule that never fires.
 */
export function drawdownDefault(
  preference: { value: unknown; attributable: boolean } | null,
  instrumentScoped: boolean,
): string | null {
  if (preference === null || !instrumentScoped) return null;
  if (!preference.attributable || typeof preference.value !== "number") return null;
  return String(preference.value);
}
