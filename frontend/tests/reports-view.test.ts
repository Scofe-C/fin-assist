import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  COVERAGE_WARN,
  FACT_REASONS,
  REPORT_REASONS,
  type Facts,
  type ReportSummary,
  coverageLabel,
  coverageState,
  csvHref,
  fieldKey,
  figureFormat,
  REPORT_FOCUS,
  figureState,
  focusKey,
  focusState,
  isRefusal,
  printHref,
  proseState,
  reasonKey,
  reportHref,
  reportReasonKey,
  withheldByReason,
  withheldLabel,
} from "../lib/reports-view";

/**
 * Every decision `/reports` makes, and the two seams that cannot be typed.
 *
 * The reason tuples are mirrors of Python constants -- `openapi.json` types a
 * `reason` as a bare string, so the closed set does not survive the schema -- and
 * the message keys are looked up by a template rather than by a literal. Both are
 * places where a rename compiles and then renders nothing, which is exactly what
 * this file is for.
 */

const MESSAGES = ["en", "zh"].map((locale) => ({
  locale,
  keys: new Set(
    Object.keys(
      JSON.parse(
        readFileSync(join(__dirname, "..", "messages", `${locale}.json`), "utf8"),
      ) as Record<string, string>,
    ),
  ),
}));

function summary(over: Partial<ReportSummary> = {}): ReportSummary {
  return {
    id: 1,
    period_kind: "monthly",
    period_start: "2026-07-01",
    period_end: "2026-07-31",
    status: "published",
    facts_version: "1.0.0",
    narrative_available: true,
    published_at: "2026-08-01T00:00:00+00:00",
    created_at: "2026-08-01T00:00:00+00:00",
    coverage: "1",
    twr: "0.0848",
    pnl_total: "16227.03",
    ...over,
  } as ReportSummary;
}

const WITHHELD = { available: false as const, reason: "not_implemented" };

function facts(): Facts {
  return {
    facts_version: "1.0.0",
    period: {
      kind: "monthly",
      start: "2026-07-01",
      end: "2026-07-31",
      calendar: "XNYS",
      sessions_count: 22,
      partial: false,
    },
    base_currency: "USD",
    data_quality: {
      coverage: "0.9091",
      covered_sessions: 20,
      stale_instruments: {
        available: false,
        reason: "not_meaningful_for_closed_period",
      },
      fx_as_of: "2026-07-31",
      // Symbols. `series.incomplete` is "the instruments that withheld at least one
      // day", and this fixture held ISO dates while the header subtracted its
      // length from a session count.
      missing_bars: ["SOLUSDT"],
    },
    value: {
      start: "172430.54",
      end: "205973.05",
      net_flow: "15717.69",
      twr: "0.0848",
      mwr: WITHHELD,
    },
    pnl: {
      total: "16227.03",
      realized: "-654.18",
      unrealized_change: "16881.21",
      dividends: "0",
      fees: "12.5",
      fx_effect: WITHHELD,
    },
    attribution: [
      { symbol: "MSFT", contribution: "4495.88", weight_avg: "0.0785", return: "0.2458" },
    ],
    benchmark: { available: false, reason: "no_benchmark" },
    risk: {
      portfolio_sigma_ann: { available: false, reason: "metric_not_computed" },
      max_drawdown: WITHHELD,
      var95_1d: { available: false, reason: "metric_not_computed" },
      hhi: { available: false, reason: "metric_not_computed" },
      top1_weight: "0.3528",
      avg_pairwise_corr: { available: false, reason: "not_enough_holdings" },
    },
    risk_context: { available: false, reason: "no_benchmark" },
    alerts: { available: false, reason: "system_not_running_in_period" },
    positions: { opened: [], closed: [], count_end: 9 },
    prev_period: { available: false, reason: "no_prior_period" },
  } as unknown as Facts;
}

describe("the reason tuples", () => {
  it("has a message key in both catalogues for every token", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const reason of FACT_REASONS) {
        expect(keys.has(reasonKey(reason)), `${locale}: ${reason}`).toBe(true);
      }
      for (const reason of REPORT_REASONS) {
        expect(keys.has(reportReasonKey(reason)), `${locale}: ${reason}`).toBe(true);
      }
      // The fallbacks are keys too. A token this page has not been taught must
      // render a sentence rather than the token, which reads as deliberate.
      expect(keys.has("reports.reason.unknown")).toBe(true);
      expect(keys.has("reports.missing.unknown")).toBe(true);
    }
  });

  it("keeps the facts set and the report set apart", () => {
    // Unit 23's rule across two boundaries. A facts token means the report is fine
    // and one section is thin; `unknown_report` means there is nothing to open.
    const overlap = FACT_REASONS.filter((r) => (REPORT_REASONS as readonly string[]).includes(r));
    expect(overlap).toEqual([]);
    expect(reasonKey("unknown_report")).toBe("reports.reason.unknown");
    expect(reportReasonKey("not_implemented")).toBe("reports.missing.unknown");
  });
});

describe("figureState", () => {
  it("separates a value from a refusal", () => {
    expect(figureState("12.5")).toEqual({ kind: "value", value: "12.5" });
    expect(figureState(WITHHELD)).toEqual({
      kind: "unavailable",
      reason: "not_implemented",
    });
  });

  it("treats an absent key as a refusal and never as an empty cell", () => {
    // A document from another major may simply not have the key. Rendering blank
    // would be a zero with extra steps, which is the one thing this schema exists
    // to prevent.
    expect(figureState(null)).toEqual({
      kind: "unavailable",
      reason: "facts_version_incomparable",
    });
  });
});

describe("proseState", () => {
  it("reads availability and status together, never status alone", () => {
    expect(proseState(summary())).toBe("published");
    expect(
      proseState(summary({ narrative_available: false, status: "facts_ready" })),
    ).toBe("withheld");
    expect(proseState(summary({ narrative_available: false, status: "pending" }))).toBe(
      "pending",
    );
    expect(proseState(summary({ narrative_available: false, status: "failed" }))).toBe(
      "failed",
    );
  });

  it("does not call a facts_ready report a failure", () => {
    // Block 02 section 9 is explicit that `facts_ready` is the report's core value
    // rather than a degradation: the numbers are final and the text is an increment
    // on top of them. `withheld` and `failed` render differently for that reason.
    const state = proseState(summary({ narrative_available: false, status: "facts_ready" }));
    expect(state).not.toBe("failed");
  });

  it("has a message key for every state in both catalogues", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const state of ["published", "withheld", "pending", "failed"]) {
        expect(keys.has(`reports.prose.${state}`), `${locale}: ${state}`).toBe(true);
      }
    }
  });
});

describe("coverageState", () => {
  it("warns below the threshold Block 07 names", () => {
    expect(coverageState("1")).toBe("complete");
    expect(coverageState(COVERAGE_WARN)).toBe("complete");
    expect(coverageState("0.8999")).toBe("partial");
  });

  it("keeps unmeasurable apart from incomplete", () => {
    // A period with no sessions cannot state a ratio. Calling that "incomplete"
    // would report a measurement where there is none.
    expect(
      coverageState({ available: false, reason: "no_sessions_in_period" }),
    ).toBe("unknown");
  });

  it("has a message key for each state in both catalogues", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const state of ["complete", "partial", "unknown"]) {
        expect(keys.has(`reports.coverage.${state}`), `${locale}: ${state}`).toBe(true);
      }
    }
  });
});

describe("coverageLabel", () => {
  it("reads the count and never reconstructs one", () => {
    // The defect this replaced: `sessions_count - missing_bars.length`, where
    // `missing_bars` is `series.incomplete` -- "the instruments that withheld at
    // least one day". A number of holdings subtracted from a number of sessions,
    // printed as the most important element on the page.
    const document = facts();
    expect(coverageLabel(document, "90.91%")).toEqual({
      // `complete`, not `partial`: 0.9091 is above the 0.9 threshold. The state
      // and the count are two separate readings of one field and this test asserts
      // both, which is how the first version of it was wrong about the state while
      // being right about the number.
      key: "reports.coverage.complete",
      params: { covered: "20", sessions: "22" },
    });
    // One withheld instrument in the fixture, and it must not move the count.
    expect(document.data_quality.missing_bars).toHaveLength(1);
  });

  it("falls back to the ratio for a document written before the count existed", () => {
    // Facts 1.0.0. A minor bump means old rows stay readable, and the arm that
    // reads them runs against nothing else -- which is why it is here rather than
    // inside a component vitest cannot reach.
    const document = facts();
    delete (document.data_quality as { covered_sessions?: number }).covered_sessions;

    expect(coverageLabel(document, "90.91%")).toEqual({
      key: "reports.coverage.complete_ratio",
      params: { ratio: "90.91%", sessions: "22" },
    });
  });

  it("has every key it can produce in both catalogues", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const key of [
        "reports.coverage.complete",
        "reports.coverage.partial",
        "reports.coverage.unknown",
        "reports.coverage.complete_ratio",
        "reports.coverage.partial_ratio",
        "reports.coverage.incomplete_instruments",
      ]) {
        expect(keys.has(key), `${locale}: ${key}`).toBe(true);
      }
    }
  });

  it("has a body key for every prose state, including the unreachable one", () => {
    // `proseState` returns "published" whenever `narrative_available` is true, and
    // the detail page's else-branch renders `reports.prose.${state}.body`. That
    // pair is reachable if the delivered narrative row cannot be found, and the
    // failure mode is the raw key on screen -- which is what `reasonKey`'s fallback
    // exists to prevent one layer up.
    for (const { locale, keys } of MESSAGES) {
      for (const state of ["published", "withheld", "pending", "failed"]) {
        expect(keys.has(`reports.prose.${state}.body`), `${locale}: ${state}`).toBe(true);
      }
    }
  });
});

describe("isRefusal", () => {
  it("asks what available is, not whether it is there", () => {
    // Found by the test below and worth its own case. `Unavailable` is
    // `{available: false}` and `AlertsFired` is `{available: true, fired}`, so a
    // presence check calls a section that fired three times "withheld" -- with a
    // `reason` of `undefined`, which then renders as the unknown-token fallback.
    // The project has paid for this shape twice already, once in Python and once
    // in the Lua that Redis runs: a marker needs an explicit branch at every
    // comparison site.
    expect(isRefusal({ available: false, reason: "no_benchmark" })).toBe(true);
    expect(isRefusal({ available: true, fired: 3, by_rule: [], unresolved: [] })).toBe(false);
    expect(isRefusal("0.5")).toBe(false);
    expect(isRefusal(null)).toBe(false);
  });

  it("does not report an available section as a refusal with no reason", () => {
    const fired = { available: true, fired: 3, by_rule: [], unresolved: [] };
    expect(figureState(fired as never)).not.toMatchObject({ kind: "unavailable" });
  });
});

describe("withheldByReason", () => {
  it("groups by cause rather than listing each field", () => {
    const groups = withheldByReason(facts());
    const byReason = Object.fromEntries(groups.map((g) => [g.reason, g.fields]));

    // Three risk metrics share one cause, and saying it three times would hide
    // that they are one thing to fix.
    expect(byReason.metric_not_computed).toEqual([
      "risk.portfolio_sigma_ann",
      "risk.var95_1d",
      "risk.hhi",
    ]);
    expect(byReason.not_implemented).toEqual([
      "value.mwr",
      "pnl.fx_effect",
      "risk.max_drawdown",
    ]);
    expect(byReason.no_benchmark).toEqual(["section.benchmark", "section.risk_context"]);
    expect(byReason.no_prior_period).toEqual(["section.prev_period"]);
  });

  it("names every field it groups with a key both catalogues have", () => {
    const groups = withheldByReason(facts());
    for (const { locale, keys } of MESSAGES) {
      for (const group of groups) {
        for (const field of group.fields) {
          const [section, name] = field.split(".");
          expect(keys.has(fieldKey(section, name)), `${locale}: ${field}`).toBe(true);
        }
      }
    }
  });

  it("explains a refusal inside a previous period that is otherwise present", () => {
    // Found by rendering a real report rather than by a test. The walk asked only
    // whether the whole `prev_period` block had refused, so a previous period whose
    // HHI was never computed showed `unavailable` in that panel with the reason
    // nowhere on the page.
    const document = facts();
    document.prev_period = {
      twr: "0.0305",
      pnl_total: "6295.51",
      hhi: { available: false, reason: "metric_not_computed" },
      portfolio_sigma_ann: { available: false, reason: "metric_not_computed" },
    } as never;

    const groups = withheldByReason(document);
    const metric = groups.find((g) => g.reason === "metric_not_computed");

    expect(metric?.fields).toContain("prev_period.hhi");
    expect(metric?.fields).toContain("prev_period.portfolio_sigma_ann");
    // Still grouped with the current period's metrics, because it is one cause.
    expect(metric?.fields).toContain("risk.hhi");
  });

  it("returns nothing for a document that states everything", () => {
    const complete = facts();
    complete.value.mwr = "0.07" as never;
    complete.pnl.fx_effect = "0" as never;
    complete.risk = {
      portfolio_sigma_ann: "0.18",
      max_drawdown: "0.1",
      var95_1d: "0.02",
      hhi: "0.2",
      top1_weight: "0.35",
      avg_pairwise_corr: "0.4",
    } as never;
    complete.data_quality.stale_instruments = "none" as never;
    complete.benchmark = "SPY" as never;
    complete.risk_context = "ok" as never;
    complete.alerts = { available: true, fired: 0, by_rule: [], unresolved: [] } as never;
    complete.prev_period = {
      twr: "0.02",
      pnl_total: "1",
      hhi: "0.2",
      portfolio_sigma_ann: "0.1",
    } as never;

    expect(withheldByReason(complete)).toEqual([]);
  });
});

describe("withheldLabel", () => {
  it("qualifies a previous-period field and nothing else", () => {
    // `prev_period.hhi` and `risk.hhi` share a label. In a list of what a report
    // cannot say, the same words twice for two different documents is worse than
    // silence, and everything outside that block needs no qualifier.
    expect(withheldLabel("risk.hhi")).toEqual({
      section: null,
      field: "reports.field.risk.hhi",
    });
    expect(withheldLabel("prev_period.hhi")).toEqual({
      section: "reports.section.prev_period",
      field: "reports.field.prev_period.hhi",
    });
  });
});

describe("figureFormat", () => {
  it("tells a ratio from an amount, because nothing in the type does", () => {
    // Both are decimal strings on the wire. A ratio through the money formatter
    // reads `0.08 USD` -- a very small amount of money rather than an 8% return --
    // and nothing about that is a type error.
    expect(figureFormat("value", "twr")).toBe("ratio");
    expect(figureFormat("value", "start")).toBe("money");
    expect(figureFormat("risk", "hhi")).toBe("ratio");
    expect(figureFormat("pnl", "total")).toBe("money");
    expect(figureFormat("attribution", "contribution")).toBe("money");
    expect(figureFormat("attribution", "weight_avg")).toBe("ratio");
    expect(figureFormat("positions", "count_end")).toBe("count");
  });
});

describe("focusState", () => {
  // Facts 1.2.0. Three answers rather than a boolean, because "no reading
  // preference was applied" and "this document was frozen before preferences could
  // apply" are different claims about a frozen artefact, and a page that renders
  // them the same way asserts a decision that was never taken.
  it("says nothing about a document written before preferences could shape one", () => {
    expect(focusState(facts())).toEqual({ kind: "absent" });
  });

  it("distinguishes no preference applied from no preference recorded", () => {
    const document = facts() as Facts & { preferences?: unknown };
    document.preferences = { snapshot: {}, focus_applied: false };
    expect(focusState(document)).toEqual({ kind: "default" });
  });

  it("names the focus that shaped the document", () => {
    const document = facts() as Facts & { preferences?: unknown };
    document.preferences = {
      snapshot: { report_focus: { value: "performance", source: "form" } },
      focus_applied: true,
    };
    expect(focusState(document)).toEqual({ kind: "applied", focus: "performance" });
  });

  it("reads focus_applied off the wire rather than recomputing it", () => {
    // Which tiers count as the reader's own is `domain/preferences.ATTRIBUTABLE`'s
    // decision. A page re-deriving it from `source` is a second classifier, and the
    // one that can disagree with the prompt -- the rule Unit 30b wrote for
    // `attributable`, one page over.
    const document = facts() as Facts & { preferences?: unknown };
    document.preferences = {
      snapshot: { report_focus: { value: "risk", source: "default", seen_at: null } },
      focus_applied: false,
    };
    expect(focusState(document)).toEqual({ kind: "default" });
  });
});

describe("focusKey", () => {
  it("has a label for every value the vocabulary allows, in both catalogues", () => {
    for (const focus of REPORT_FOCUS) {
      for (const { locale, keys } of MESSAGES) {
        expect(keys.has(focusKey(focus)), `${locale} is missing ${focusKey(focus)}`).toBe(
          true,
        );
      }
    }
  });

  it("never prints an unrecognised value raw", () => {
    // A bare token on a page reads as deliberate, which is worse than a blank.
    expect(focusKey("apocalypse")).toBe("reports.focus.unknown");
    for (const { keys } of MESSAGES) {
      expect(keys.has("reports.focus.unknown")).toBe(true);
      expect(keys.has("reports.prose.focus.applied")).toBe(true);
      expect(keys.has("reports.prose.focus.default")).toBe(true);
    }
  });
});

describe("hrefs", () => {
  it("carries the scope on the way in, through the one builder", () => {
    // `scopeHref`, not a template literal here. Every link in this application
    // carries `?account=` the same way, and a second construction of it is how one
    // page starts dropping the scope while the rest keep it.
    expect(reportHref(12, null)).toBe("/reports/12");
    expect(reportHref(12, 3)).toBe("/reports/12?account=3");
  });

  it("sends the file through the BFF rather than to the API", () => {
    // `INTERNAL_API_TOKEN` has exactly one reader and a browser cannot be given it,
    // so a link straight at `/v1/...` would 401 or leak the token.
    expect(csvHref(12)).toBe("/api/reports/12/csv");
    expect(csvHref(12).startsWith("/v1")).toBe(false);
    expect(printHref(12)).toBe("/reports/12/print");
  });
});
