import type { components } from "./api-types";
import { scopeHref } from "./board";
import { compareAmounts } from "./money";

/**
 * Every decision `/reports` makes, as values a node-only test can assert over.
 *
 * `vitest.config.ts` is node-only on purpose, so a decision left inside JSX is a
 * decision with no possible test -- which is why the cross-block table asks for one
 * to move here **before** a second consumer exists rather than after. This page has
 * three consumers from the start: the list, the detail, and the printable view, and
 * the third is the one nobody will open again to check.
 *
 * ## Two closed sets, mirrored rather than derived
 *
 * `FACT_REASONS` and `REPORT_REASONS` restate `services/report`'s tuples, and a test
 * pins both against `frontend/messages/{en,zh}.json`. They cannot be derived:
 * `api-types.ts` is generated from `openapi.json`, where a `Figure` is
 * `string | Unavailable` and `Unavailable.reason` is a bare `string` -- the tuple's
 * membership is a Python constant that does not survive the schema. So the mirror is
 * the seam, and the test is what keeps it honest.
 *
 * They stay two sets for the reason Unit 23 gave: a facts token means the report is
 * fine and one section of it is thin, `unknown_report` means there is nothing to
 * open. Merging them would let a page render "not implemented in this build" where
 * the honest answer is that the document does not exist.
 */

export type ReportList = components["schemas"]["ReportListOut"];
export type ReportSummary = components["schemas"]["ReportSummaryOut"];
export type Report = components["schemas"]["ReportOut"];
export type Facts = components["schemas"]["FactsV1"];
export type Narrative = components["schemas"]["NarrativeOut"];

/** A figure, or the reason there is not one. The wire shape of `Figure`. */
export type Figure = string | { available: false; reason: string } | null;

/**
 * Every reason a facts section can be absent, mirroring
 * `services/report.FACT_UNAVAILABLE_KINDS`.
 *
 * The order is that tuple's own: the two domain tuples it is composed from first,
 * then the service's literals. Kept so a diff between the two files reads as a diff
 * rather than as a reordering.
 */
export const FACT_REASONS = [
  "insufficient_history",
  "weights_withheld",
  "not_enough_holdings",
  "no_benchmark",
  "insufficient_valuations",
  "valuation_withheld",
  "no_capital_at_risk",
  "fx_rate_missing",
  "no_transactions",
  "window_before_first_trade",
  "unknown_symbol",
  "not_held_in_scope",
  "not_implemented",
  "not_applicable_to_period_kind",
  "metric_not_computed",
  "system_not_running_in_period",
  "not_meaningful_for_closed_period",
  "no_sessions_in_period",
  "single_currency_portfolio",
  "no_prior_period",
  "facts_version_incomparable",
] as const;

/** Why there is no report to open. `services/report.REPORT_UNAVAILABLE_KINDS`. */
export const REPORT_REASONS = ["unknown_report"] as const;

export type FactReason = (typeof FACT_REASONS)[number];

/**
 * Below this, the coverage header is a warning rather than a statement.
 *
 * Block 07 section 2.2 point 4: "`coverage < 0.9` and the report says so at the
 * top". A threshold rather than a gradient because the reader's decision is binary
 * -- keep reading, or go and find out what is missing first.
 */
export const COVERAGE_WARN = "0.9";

/** What a figure is, decided once so three renderers cannot disagree. */
export type FigureState =
  | { kind: "value"; value: string }
  | { kind: "unavailable"; reason: string };

/**
 * Whether a wire value is a refusal, asked of the **value** of `available` and
 * never of its presence.
 *
 * `Unavailable` is `{available: false, reason}` and `AlertsFired` is
 * `{available: true, fired, ...}` -- so `"available" in block` is true of both, and
 * a whole alerts section that fired three times reads as withheld with a `reason`
 * of `undefined`. That is the project's marker rule at a third boundary: a sentinel
 * needs an explicit branch at every comparison site, and "the key exists" is not
 * the comparison.
 */
export function isRefusal(value: unknown): value is { available: false; reason: string } {
  return (
    typeof value === "object" &&
    value !== null &&
    (value as { available?: unknown }).available === false
  );
}

export function figureState(figure: Figure): FigureState {
  if (figure === null || figure === undefined) {
    // Not a case the schema produces, and it is handled rather than thrown: an
    // absent key from a document written under a version this code cannot read
    // must render as a refusal, not as an empty cell that looks like zero.
    return { kind: "unavailable", reason: "facts_version_incomparable" };
  }
  if (typeof figure === "string") return { kind: "value", value: figure };
  if (isRefusal(figure)) return { kind: "unavailable", reason: figure.reason };
  // A composite that is present -- an `alerts` block that did fire. Not this
  // function's subject, and answering "unavailable" here is what produced a
  // refusal carrying `reason: undefined`.
  return { kind: "value", value: "" };
}

/**
 * The message key for a reason token, and the fallback that must never be silent.
 *
 * A token the frontend has not been taught renders as `reports.reason.unknown`
 * rather than as the token itself. Rendering the raw token would look deliberate,
 * which is worse than a blank -- `services/report._REASON_TEXT` says the same thing
 * about the backend's own rendering, and this is that rule at the second boundary.
 */
export function reasonKey(reason: string): string {
  return (FACT_REASONS as readonly string[]).includes(reason)
    ? `reports.reason.${reason}`
    : "reports.reason.unknown";
}

/** Why a report could not be opened at all. A different set, and a different key. */
export function reportReasonKey(reason: string | null | undefined): string {
  return reason && (REPORT_REASONS as readonly string[]).includes(reason)
    ? `reports.missing.${reason}`
    : "reports.missing.unknown";
}

/**
 * Whether there is prose, and if not, which of three reasons.
 *
 * Read off `narrative_available` and `status` together, never off `status` alone.
 * `facts_ready` is the interesting one and Block 02 section 9 is explicit that it
 * is **not a failure**: the numbers are final and complete, and the text is an
 * increment on top of them that did not arrive. A page that rendered it as an error
 * would be telling a reader their report is broken when it is finished.
 */
export type ProseState = "published" | "withheld" | "pending" | "failed";

export function proseState(summary: ReportSummary): ProseState {
  if (summary.narrative_available) return "published";
  if (summary.status === "pending") return "pending";
  if (summary.status === "failed") return "failed";
  return "withheld";
}

/**
 * Whether the coverage header is a statement or a warning.
 *
 * `unknown` is its own answer and not folded into `partial`. A period with no
 * sessions at all cannot state a ratio, and calling that "incomplete" would be a
 * measurement where there is none.
 */
export type CoverageState = "complete" | "partial" | "unknown";

export function coverageState(coverage: Figure): CoverageState {
  const state = figureState(coverage);
  if (state.kind === "unavailable") return "unknown";
  return compareAmounts(state.value, COVERAGE_WARN) < 0 ? "partial" : "complete";
}

/**
 * The coverage header's message key and its placeholders.
 *
 * Here rather than in the component for the reason the cross-block table gives:
 * `vitest.config.ts` is node-only, so a branch inside JSX is a branch with no
 * possible test -- and this one has three arms, one of which only ever runs against
 * documents written before `covered_sessions` existed. That arm would be exercised
 * by nothing and noticed by nobody.
 *
 * The count is **read, never derived**. The first version computed it as
 * `sessions_count - missing_bars.length`, and `missing_bars` is `series.incomplete`,
 * whose own docstring says it holds the *instruments* that withheld at least one
 * day. So the page subtracted a number of holdings from a number of sessions and
 * printed it as the element `page-reports.md` calls the most important on the page.
 */
export type CoverageLabel = { key: string; params: Record<string, string> };

export function coverageLabel(facts: Facts, ratioText: string): CoverageLabel {
  const state = coverageState(facts.data_quality.coverage as Figure);
  if (state === "unknown") return { key: "reports.coverage.unknown", params: {} };

  const sessions = String(facts.period.sessions_count);
  const covered = (facts.data_quality as { covered_sessions?: number }).covered_sessions;
  // Facts 1.0.0 carries no count, which is what a minor bump means. The ratio is
  // stated on its own rather than a count being reconstructed from it -- that
  // reconstruction is the defect this function exists to have removed.
  return covered === undefined
    ? { key: `reports.coverage.${state}_ratio`, params: { ratio: ratioText, sessions } }
    : { key: `reports.coverage.${state}`, params: { covered: String(covered), sessions } };
}

/**
 * Which fields this report cannot state, grouped by why.
 *
 * Grouped rather than listed because the reasons repeat: five risk metrics share
 * `metric_not_computed` and three unrelated fields share `not_implemented`, so a
 * flat list is the same sentence five times and hides that they are one cause.
 * This is also the shape `report@1` asks the narrative's third paragraph for, and
 * the two agreeing is not a coincidence -- both read the same document.
 *
 * Order is first appearance, so the reader meets reasons in the order the page
 * showed the fields, rather than in an alphabetical order that means nothing.
 */
export type WithheldGroup = { reason: string; fields: string[] };

export function withheldByReason(facts: Facts): WithheldGroup[] {
  const groups = new Map<string, string[]>();
  const add = (section: string, field: string, figure: Figure) => {
    const state = figureState(figure);
    if (state.kind !== "unavailable") return;
    const key = `${section}.${field}`;
    const existing = groups.get(state.reason);
    if (existing) existing.push(key);
    else groups.set(state.reason, [key]);
  };

  const quality = facts.data_quality as unknown as Record<string, Figure>;
  for (const field of ["coverage", "stale_instruments", "fx_as_of"]) {
    add("data_quality", field, quality[field]);
  }
  for (const section of ["value", "pnl", "risk"] as const) {
    const block = facts[section] as unknown as Record<string, Figure>;
    for (const field of Object.keys(block)) add(section, field, block[field]);
  }
  // The four sections that can refuse as a whole. Their own name is the field, so
  // the group reads "benchmark: no benchmark series" rather than
  // "benchmark.benchmark".
  for (const section of ["benchmark", "risk_context", "alerts", "prev_period"] as const) {
    const block = facts[section] as unknown;
    if (isRefusal(block)) add("section", section, block);
  }
  // And `prev_period`'s own fields when the block is present. Found by rendering a
  // real report: a previous period whose HHI was never computed showed `unavailable`
  // in that panel with the reason nowhere on the page, because the walk above only
  // asked whether the whole block had refused. Four more figures, and they are the
  // only ones on the page describing a different document.
  const prev = facts.prev_period as unknown;
  if (!isRefusal(prev) && prev !== null && typeof prev === "object") {
    for (const [field, figure] of Object.entries(prev as Record<string, Figure>)) {
      add("prev_period", field, figure);
    }
  }
  return [...groups].map(([reason, fields]) => ({ reason, fields }));
}

/**
 * The message keys one withheld field renders under.
 *
 * Two keys rather than one, because `prev_period.hhi` and `risk.hhi` share a label
 * -- both are "Concentration (HHI)" -- and in a list of what a report cannot say,
 * the same words appearing twice for two different documents is worse than saying
 * nothing. Everything else needs no qualifier, so it gets none.
 */
export function withheldLabel(field: string): { section: string | null; field: string } {
  const [section, name] = field.split(".");
  return {
    section: section === "prev_period" ? "reports.section.prev_period" : null,
    field: fieldKey(section, name),
  };
}

/**
 * The label key for one facts field.
 *
 * A function rather than a flat map so an unknown field renders under a key the
 * catalogue check will fail on, instead of falling through to an empty string. The
 * two catalogues are compared key for key by `scripts/check_message_catalogues.py`,
 * so a missing label is a failing gate rather than a blank cell in production.
 */
export function fieldKey(section: string, field: string): string {
  return `reports.field.${section}.${field}`;
}

/** The sections a facts document renders, in the order Block 07 section 2.1 lists them. */
export const FIGURE_SECTIONS = ["value", "pnl", "risk"] as const;

export type FigureSection = (typeof FIGURE_SECTIONS)[number];

/**
 * How one figure should be formatted, decided here rather than at each cell.
 *
 * The alternative is a `fmtPct` or a `fmtMoney` chosen inline per field, in three
 * components, and the failure is silent: a ratio through `fmtMoney` reads
 * `0.08 USD` and looks like a very small amount of money rather than an 8% return.
 * Nothing in the type system separates the two -- both are decimal strings.
 */
export type FigureFormat = "money" | "ratio" | "count";

const RATIOS = new Set([
  "value.twr",
  "value.mwr",
  "data_quality.coverage",
  "risk.portfolio_sigma_ann",
  "risk.max_drawdown",
  "risk.var95_1d",
  "risk.hhi",
  "risk.top1_weight",
  "risk.avg_pairwise_corr",
  "prev_period.twr",
  "prev_period.hhi",
  "prev_period.portfolio_sigma_ann",
  "attribution.weight_avg",
  "attribution.return",
]);

export function figureFormat(section: string, field: string): FigureFormat {
  if (RATIOS.has(`${section}.${field}`)) return "ratio";
  if (field === "sessions_count" || field === "count_end" || field === "fired") {
    return "count";
  }
  return "money";
}

/**
 * Where a report lives, and where its file lives.
 *
 * The scope rides along for the reason every other link on this application carries
 * it: `?account=` is a preference about what you are looking at, and losing it on
 * one navigation is what makes a switcher feel broken. It changes nothing about a
 * report -- `agent_report` writes the whole portfolio -- and that is worth saying
 * here rather than leaving somebody to discover the parameter has no effect.
 */
export function reportHref(id: number, accountId: number | null): string {
  return scopeHref(`/reports/${id}`, accountId);
}

export function printHref(id: number): string {
  return `/reports/${id}/print`;
}

/**
 * The download path, which goes through the BFF rather than to the API.
 *
 * The second route handler this frontend has, and it earns that: `INTERNAL_API_TOKEN`
 * has exactly one reader and a browser cannot be given it, so a link straight to
 * `/v1/reports/{id}/csv` would either 401 or require shipping the token to the
 * client. Every JSON read on this page is a server component and needs no route.
 */
export function csvHref(id: number): string {
  return `/api/reports/${id}/csv`;
}

/**
 * Which reading this report was written for, if any.
 *
 * Block 07 section 3.5 lets one preference change what a report states -- a reader
 * who says they read these for risk gets figures a weekly report otherwise withholds
 * -- so the document has to be able to say so. Two reports of the same period kind
 * with different fields in them, and nothing on the page explaining why, is worse
 * than either report alone.
 *
 * Three answers, and the middle one is the reason this is a function rather than a
 * boolean read inline:
 *
 *   `absent`   facts 1.1.0 or earlier. The key does not exist, and inventing
 *              "no focus" for it would claim a decision was taken.
 *   `default`  the document was frozen with no attributable focus, so the period
 *              kind decided everything. Not the same claim as `absent`.
 *   `applied`  a focus the reader chose shaped it, and it is named.
 *
 * `focus_applied` is read, never recomputed from the snapshot. Which tiers count as
 * the reader's own is `domain/preferences.ATTRIBUTABLE`'s decision, and Unit 30b's
 * rule about `attributable` on the wire applies here for the same reason: a page
 * that re-derives it is a second classifier that can disagree with the prompt.
 */
export type FocusState =
  | { kind: "absent" }
  | { kind: "default" }
  | { kind: "applied"; focus: string };

/**
 * The vocabulary `report_focus` can hold, mirroring
 * `domain/preferences.VALUE_CHOICES["report_focus"]`.
 *
 * Mirrored for the reason `FACT_REASONS` is: the snapshot crosses the wire as a
 * loose object, so no closed set survives the schema. A value outside it renders as
 * the unknown label rather than as itself -- a raw token on a page reads as
 * deliberate.
 */
export const REPORT_FOCUS = ["risk", "performance", "allocation"] as const;

export function focusState(facts: Facts): FocusState {
  const block = (facts as { preferences?: { focus_applied?: boolean; snapshot?: unknown } })
    .preferences;
  if (block === undefined) return { kind: "absent" };
  if (block.focus_applied !== true) return { kind: "default" };

  const snapshot = (block.snapshot ?? {}) as Record<string, { value?: unknown } | undefined>;
  const focus = snapshot.report_focus?.value;
  return { kind: "applied", focus: typeof focus === "string" ? focus : "" };
}

/** The focus label's message key. An unrecognised value is not printed raw. */
export function focusKey(focus: string): string {
  return (REPORT_FOCUS as readonly string[]).includes(focus)
    ? `reports.focus.${focus}`
    : "reports.focus.unknown";
}
