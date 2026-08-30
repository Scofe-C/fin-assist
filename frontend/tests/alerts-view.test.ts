import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import {
  ACK_OUTCOMES,
  CAPABILITY_KEYS,
  CHIP_KINDS,
  CHIP_TREATMENTS,
  CREATABLE_METRICS,
  CREATABLE_REFERENCES,
  CREATABLE_RULE_TYPES,
  LIVE_DURATION_KEYS,
  METRIC_IS_PERCENT,
  NOTIFICATION_KEYS,
  REFERENCE_KEYS,
  RULE_COMPARATORS,
  RULE_CREATE_OUTCOMES,
  RULE_RETIRE_OUTCOMES,
  RULE_TYPE_KEYS,
  TRACE_KEYS,
  accountLabel,
  ackOutcomeKey,
  actionableCount,
  alertHref,
  attentionRank,
  canAcknowledge,
  capabilityLabelKey,
  chipKind,
  compareAlerts,
  drawdownDefault,
  fansOutOverInstruments,
  firedTodayLabel,
  isSelected,
  listHref,
  notificationKey,
  parseSelection,
  pendingOverdue,
  queuedForSeconds,
  referenceKey,
  ruleOutcomeKey,
  ruleTypeKey,
  saysNoFurtherEvaluation,
  snapshotState,
  sortedAlerts,
  subjectKey,
  sustainRemainingSeconds,
  type AlertRow,
} from "../lib/alerts-view";

/**
 * `/alerts` has the highest density of states in the product, and the most chances to make
 * an absence look like a verdict. Every decision it makes is a value in `lib/alerts-view.ts`
 * for the reason three earlier units paid for: `vitest.config.ts` is node-only, so a branch
 * written in JSX is a branch no test can reach.
 *
 * Criterion 1 -- "the eight chip treatments are distinguishable with colour removed
 * entirely" -- is checked here rather than by `scripts/measure_layout.py`, which reports
 * geometry and cannot see this at all.
 */

const NOW = Date.parse("2026-08-18T12:00:00Z");

function row(overrides: Partial<AlertRow> = {}): AlertRow {
  return {
    rule_key: "dd",
    rule_version: 1,
    rule_type: "drawdown_from_ref",
    reference: "prev_close",
    metric: null,
    threshold: "0.05",
    hysteresis: "0.01",
    sustain_seconds: 60,
    cooldown_minutes: 60,
    max_per_trading_day: 1,
    symbol: "BTCUSDT",
    exchange: "CRYPTO",
    currency: "USD",
    account_id: 3,
    account_name: "Crypto exchange",
    capability: "evaluated",
    state: "OK",
    state_before_insufficient: null,
    condition_met_since: null,
    sustain_deadline: null,
    trading_day: "2026-08-18",
    fired_today: 0,
    last_fired_at: null,
    state_updated_at: "2026-08-18T11:59:00Z",
    last_reason: "condition not met",
    last_reason_at: "2026-08-18T11:00:00Z",
    last_from_state: "PENDING",
    notification: null,
    notification_queued_at: null,
    notification_due_at: null,
    notification_sent_at: null,
    ...overrides,
  };
}

describe("the eight chip treatments", () => {
  it("has exactly one treatment per chip and no orphans", () => {
    expect(CHIP_KINDS).toHaveLength(8);
    expect(Object.keys(CHIP_TREATMENTS).sort()).toEqual([...CHIP_KINDS].sort());
  });

  it("is pairwise distinguishable with colour removed entirely", () => {
    // The whole treatment, not one axis of it. `FIRING` and `ACKED` share a glyph
    // deliberately -- the spec calls ACKED "an outline of the same shape" -- and `OK` and
    // `RESOLVED` share a border, distinguished by the glyph instead. So neither axis alone
    // separates the eight, and asserting on either alone would pass while two chips looked
    // identical.
    const fingerprints = CHIP_KINDS.map((kind) => {
      const treatment = CHIP_TREATMENTS[kind];
      return `${treatment.className}|${treatment.glyphKey}`;
    });
    expect(new Set(fingerprints).size).toBe(8);
  });

  it("never carries a direction-of-money token", () => {
    // Section 2 of the brief reserves hue for the direction of money. An alert state is a
    // position in a state machine, not a gain or a loss, so every distinction above has to
    // be structural -- and this is the assertion that stops somebody reaching for the one
    // channel that would make FIRING obvious.
    for (const kind of CHIP_KINDS) {
      const className = CHIP_TREATMENTS[kind].className;
      expect(className).not.toContain("fg-up");
      expect(className).not.toContain("fg-down");
      expect(className).not.toContain("text-up");
      expect(className).not.toContain("text-down");
    }
  });

  it("carries a label and a glyph key for every chip", () => {
    for (const kind of CHIP_KINDS) {
      expect(CHIP_TREATMENTS[kind].labelKey).toMatch(/^alerts\./);
      expect(CHIP_TREATMENTS[kind].glyphKey).toBe(`alerts.glyph.${kind}`);
    }
  });

  it("keeps every label and glyph in both catalogues", () => {
    // The `tokens.test.ts` habit: read the value the component uses and check the
    // catalogue actually has it, rather than trusting that both were edited together. A
    // missing key renders as the key on the page, which no type can catch.
    for (const locale of ["en", "zh"]) {
      const catalogue = JSON.parse(
        readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
      ) as Record<string, string>;
      for (const kind of CHIP_KINDS) {
        expect(catalogue[CHIP_TREATMENTS[kind].labelKey], `${locale} ${kind} label`).toBeTruthy();
        expect(catalogue[CHIP_TREATMENTS[kind].glyphKey], `${locale} ${kind} glyph`).toBeTruthy();
      }
      for (const key of Object.values(CAPABILITY_KEYS)) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
      for (const key of Object.values(NOTIFICATION_KEYS)) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
      for (const key of Object.values(RULE_TYPE_KEYS)) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
      for (const key of Object.values(REFERENCE_KEYS)) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
      for (const outcome of ACK_OUTCOMES) {
        expect(catalogue[ackOutcomeKey(outcome)], `${locale} ${outcome}`).toBeTruthy();
      }
      // The two lists the client islands are handed, and the only new thing in this unit
      // that had no guard at all. `i18n.pick` **silently drops** a key the catalogue does
      // not have -- by design, because throwing would take a page down over a copy edit --
      // so a typo in either list puts `token.age.s` on the page and nothing fails. That is
      // the same seam that produced two boundary defects today, and this is the last hole
      // left in it.
      for (const key of [...LIVE_DURATION_KEYS, ...TRACE_KEYS]) {
        expect(catalogue[key], `${locale} island key ${key}`).toBeTruthy();
      }
    }
  });

  it("gives the two absences different borders", () => {
    // `never_evaluated` waits for the next evaluation; `no_evaluator` waits for somebody to
    // write code. Dotted against dashed is what keeps a reader from being sent to implement
    // a module for a rule that is simply new.
    expect(CHIP_TREATMENTS.never_evaluated.className).toContain("border-dotted");
    expect(CHIP_TREATMENTS.no_evaluator.className).toContain("border-dashed");
  });
});

describe("chipKind", () => {
  it("reads capability before state, on the case that discriminates", () => {
    // The **common** case, and the only one that separates the two orderings: a rule with
    // no evaluator has no state row, so `capability` and `state === null` are both true and
    // whichever test runs first decides. Reversed, every unevaluated rule reads as *never
    // evaluated* -- telling a reader to wait for the next evaluation for a rule nothing
    // will ever evaluate.
    //
    // The first version of this test used a non-null state, so both orderings hit the
    // capability branch and it passed with the order swapped. That is the
    // passes-for-an-unrelated-reason shape this project has now paid for five times, and it
    // was caught by mutation rather than by review.
    const unevaluated = row({ capability: "no_type_evaluator", state: null });
    expect(chipKind(unevaluated)).toBe("no_evaluator");
    expect(chipKind(unevaluated)).not.toBe("never_evaluated");
  });

  it("also prefers capability over a state row left behind by a code change", () => {
    // Not reachable by editing a rule -- a new version is a new `alert_rule.id`, so a new
    // state key -- but very reachable by shrinking `EVALUATED_REFERENCES`, or by an
    // exchange dropping out of `market_clock.is_continuous`. The row survives with its id
    // unchanged, and `FIRING` is the worst thing to show for a rule nothing evaluates any
    // more.
    const stale = row({ capability: "reference_needs_clock", state: "FIRING" });
    expect(chipKind(stale)).toBe("no_evaluator");
  });

  it("calls a rule with no state never_evaluated and never OK", () => {
    expect(chipKind(row({ state: null }))).toBe("never_evaluated");
    expect(chipKind(row({ state: null }))).not.toBe("OK");
  });

  it("passes the six engine states straight through", () => {
    for (const state of [
      "OK",
      "PENDING",
      "FIRING",
      "ACKED",
      "RESOLVED",
      "INSUFFICIENT_DATA",
    ]) {
      expect(chipKind(row({ state }))).toBe(state);
    }
  });

  it("does not invent a position for a state it cannot read", () => {
    expect(chipKind(row({ state: "SOMETHING_NEW" }))).toBe("never_evaluated");
  });
});

describe("the four no-evaluator labels", () => {
  it("gives each token its own sentence", () => {
    const keys = [
      "no_type_evaluator",
      "no_reference_evaluator",
      "reference_needs_clock",
      "no_calendar_for_day",
    ].map((capability) => capabilityLabelKey(row({ capability })));
    expect(new Set(keys).size).toBe(4);
  });

  it("keeps a missing calendar and an expired one apart", () => {
    // The pair a tidy-up would merge. One is fixed by adding a venue to the
    // capture, the other by re-running a capture that has reached its horizon,
    // and a reader sent to do the wrong one finds nothing to change.
    expect(capabilityLabelKey(row({ capability: "reference_needs_clock" }))).not.toBe(
      capabilityLabelKey(row({ capability: "no_calendar_for_day" })),
    );
  });

  it("says nothing when the rule is evaluated", () => {
    expect(capabilityLabelKey(row())).toBeNull();
  });

  it("falls back rather than rendering an unknown token on the page", () => {
    expect(capabilityLabelKey(row({ capability: "something_new" }))).toBe(
      "alerts.capability.unknown",
    );
  });
});

describe("the insufficient-data snapshot", () => {
  it("reports the state it came from", () => {
    expect(
      snapshotState(row({ state: "INSUFFICIENT_DATA", state_before_insufficient: "PENDING" })),
    ).toBe("PENDING");
  });

  it("says nothing on any other state", () => {
    // The boring half. A function returning the snapshot unconditionally would pass the
    // assertion above and print "was PENDING" beside a chip that is firing.
    expect(snapshotState(row({ state: "OK", state_before_insufficient: "PENDING" }))).toBeNull();
    expect(snapshotState(row({ state: "FIRING" }))).toBeNull();
  });
});

describe("canAcknowledge", () => {
  it("offers the button while firing", () => {
    expect(canAcknowledge(row({ state: "FIRING" }))).toBe(true);
  });

  it("offers it on a blind alert that was firing", () => {
    // The state the seeded development rule spends most of its life in: it fired, the
    // reference bar aged out, and on recovery it returns to FIRING and renotifies. Hiding
    // the button would take it away from somebody who has just been mailed.
    expect(
      canAcknowledge(
        row({ state: "INSUFFICIENT_DATA", state_before_insufficient: "FIRING" }),
      ),
    ).toBe(true);
  });

  it("withholds it on a blind alert that was not firing", () => {
    expect(
      canAcknowledge(row({ state: "INSUFFICIENT_DATA", state_before_insufficient: "OK" })),
    ).toBe(false);
  });

  it("withholds it on every other state, and on a rule nothing evaluates", () => {
    for (const state of ["OK", "PENDING", "RESOLVED", "ACKED", null]) {
      expect(canAcknowledge(row({ state })), `state ${state}`).toBe(false);
    }
    expect(canAcknowledge(row({ capability: "no_type_evaluator", state: "FIRING" }))).toBe(false);
  });
});

describe("the notification, criterion 4", () => {
  it("maps the four outbox states to four different sentences", () => {
    const keys = ["pending", "sent", "failed", "abandoned"].map((notification) =>
      notificationKey(row({ notification })),
    );
    expect(new Set(keys).size).toBe(4);
  });

  it("says nothing when no mail was ever queued", () => {
    expect(notificationKey(row())).toBeNull();
  });

  it("counts the queued window only while it is pending", () => {
    const queued = row({
      notification: "pending",
      notification_queued_at: "2026-08-18T11:59:45Z",
    });
    expect(queuedForSeconds(queued, NOW)).toBe(15);
    // Once sent, a rising counter would imply something is still trying.
    expect(queuedForSeconds({ ...queued, notification: "sent" }, NOW)).toBeNull();
    expect(queuedForSeconds({ ...queued, notification: "abandoned" }, NOW)).toBeNull();
  });
});

describe("the sustain countdown", () => {
  it("subtracts the deadline the backend computed", () => {
    // The deadline is a wire field, so this only subtracts -- the `price_age_seconds` rule.
    // A frontend that recomputed it from `condition_met_since` plus `sustain_seconds` would
    // be a second derivation of a figure the backend already decided.
    const pending = row({ state: "PENDING", sustain_deadline: "2026-08-18T12:00:43Z" });
    expect(sustainRemainingSeconds(pending, NOW)).toBe(43);
  });

  it("is null on any state that has no window running", () => {
    expect(
      sustainRemainingSeconds(row({ state: "FIRING", sustain_deadline: "2026-08-18T12:00:43Z" }), NOW),
    ).toBeNull();
    expect(sustainRemainingSeconds(row({ state: "PENDING" }), NOW)).toBeNull();
  });

  it("clamps at zero and says the window has elapsed", () => {
    // Not a stall: evaluation is discrete, so up to a minute of "0s left" is the design. A
    // countdown sitting at zero with nothing said reads as broken.
    const overdue = row({ state: "PENDING", sustain_deadline: "2026-08-18T11:59:00Z" });
    expect(sustainRemainingSeconds(overdue, NOW)).toBe(0);
    expect(pendingOverdue(overdue, NOW)).toBe(true);
    const running = row({ state: "PENDING", sustain_deadline: "2026-08-18T12:00:43Z" });
    expect(pendingOverdue(running, NOW)).toBe(false);
  });
});

describe("attention ordering", () => {
  it("puts firing first and quiet last", () => {
    const alerts = [
      row({ rule_key: "quiet", state: "OK" }),
      row({ rule_key: "resolved", state: "RESOLVED" }),
      row({ rule_key: "firing", state: "FIRING" }),
      row({ rule_key: "pending", state: "PENDING" }),
    ];
    expect(sortedAlerts(alerts).map((a) => a.rule_key)).toEqual([
      "firing",
      "pending",
      "resolved",
      "quiet",
    ]);
  });

  it("does not pin an acknowledged alert to the top", () => {
    // Acknowledging has to change the page, or the button does nothing a reader can see.
    // An ACKED row is still firing and the reader has already said so.
    expect(attentionRank(row({ state: "ACKED" }))).toBeGreaterThan(
      attentionRank(row({ state: "FIRING" })),
    );
    expect(attentionRank(row({ state: "ACKED" }))).toBeGreaterThan(
      attentionRank(row({ state: "INSUFFICIENT_DATA" })),
    );
  });

  it("is fed in reverse so the order is not the fixture's own", () => {
    // `Array.prototype.sort` is stable, and Unit 12 shipped a sort test that passed with
    // the grouping disabled entirely because the fixture's insertion order already matched
    // the expected output. This one carries its own receipt.
    const alerts = [
      row({ rule_key: "quiet", state: "OK" }),
      row({ rule_key: "firing", state: "FIRING" }),
    ];
    expect(alerts.map((a) => a.rule_key)).toEqual(["quiet", "firing"]);
    expect(sortedAlerts(alerts).map((a) => a.rule_key)).toEqual(["firing", "quiet"]);
  });

  it("sorts a portfolio-scoped row after the instrument rows in its band", () => {
    const alerts = [
      row({ rule_key: "hhi", symbol: null, capability: "no_type_evaluator" }),
      row({ rule_key: "vol", symbol: "AAPL", capability: "no_type_evaluator" }),
    ];
    expect(sortedAlerts(alerts).map((a) => a.symbol)).toEqual(["AAPL", null]);
  });

  it("counts only what a reader can act on", () => {
    // A rule with no evaluator needs a developer. Counting it here would put a number in
    // front of somebody who cannot do anything about it.
    const alerts = [
      row({ state: "FIRING" }),
      row({ state: "PENDING" }),
      row({ capability: "no_type_evaluator", state: null }),
      row({ state: "INSUFFICIENT_DATA" }),
      row({ state: "OK" }),
    ];
    expect(actionableCount(alerts)).toBe(2);
  });

  it("compares equal rows as equal, so the comparator is a total order", () => {
    expect(compareAlerts(row(), row())).toBe(0);
  });
});

describe("the selection in the URL", () => {
  it("addresses an instrument alert by the pair", () => {
    // The identity of an instrument-scoped alert is the (rule, symbol) pair, and half
    // a pair is not an address.
    expect(parseSelection("dd", "BTCUSDT")).toEqual({
      scope: "instrument",
      rule: "dd",
      symbol: "BTCUSDT",
    });
    expect(parseSelection(undefined, "BTCUSDT")).toBeNull();
    expect(parseSelection("dd", "")).toBeNull();
  });

  it("addresses a portfolio alert by the rule plus an explicit scope", () => {
    // A portfolio-scoped rule has no instrument, so the rule alone identifies it.
    // Unit 27 gave `metric_threshold` an evaluator, and a row that can reach FIRING
    // and cannot be opened is a row nobody can acknowledge.
    expect(parseSelection("conc", undefined, "portfolio")).toEqual({
      scope: "portfolio",
      rule: "conc",
    });
  });

  it("does not read a missing symbol as meaning the portfolio one", () => {
    // The half that keeps the absence from becoming a value. A truncated URL carrying
    // only `?rule=` is no selection at all -- the scope has to be written down. This
    // is the sentinel hazard this project has paid for in Python and in Lua, and the
    // reason the union has a discriminant rather than a nullable symbol.
    expect(parseSelection("dd", undefined)).toBeNull();
    expect(parseSelection("dd", undefined, "")).toBeNull();
    expect(parseSelection("dd", undefined, "PORTFOLIO")).toBeNull();
    expect(parseSelection("dd", undefined, "instrument")).toBeNull();
  });

  it("prefers the symbol when both are somehow present", () => {
    // A hand-edited URL can carry both. The symbol wins because it is the more
    // specific claim, and because the alternative -- refusing outright -- would make a
    // stray parameter unrecoverable by editing the one that matters.
    expect(parseSelection("dd", "BTCUSDT", "portfolio")).toEqual({
      scope: "instrument",
      rule: "dd",
      symbol: "BTCUSDT",
    });
  });

  it("passes an unknown pair through rather than defaulting it", () => {
    // A subject refuses where a preference falls back. The detail read answers
    // `unknown_rule` or `not_paired_with_symbol`, which are sentences a reader who
    // hand-edited a URL should actually see.
    expect(parseSelection("nope", "NOSUCH")).toEqual({
      scope: "instrument",
      rule: "nope",
      symbol: "NOSUCH",
    });
  });

  it("ignores a repeated parameter rather than picking one", () => {
    expect(parseSelection(["a", "b"], "BTCUSDT")).toBeNull();
  });

  it("matches the selected row case-insensitively", () => {
    const selection = { scope: "instrument", rule: "dd", symbol: "btcusdt" } as const;
    expect(isSelected(row(), selection)).toBe(true);
    expect(isSelected(row({ rule_key: "other" }), selection)).toBe(false);
    expect(isSelected(row({ symbol: "AAPL" }), selection)).toBe(false);
  });

  it("matches a portfolio row on the rule alone", () => {
    const selection = { scope: "portfolio", rule: "conc" } as const;
    expect(isSelected(row({ rule_key: "conc", symbol: null }), selection)).toBe(true);
    expect(isSelected(row({ rule_key: "other", symbol: null }), selection)).toBe(false);
  });

  it("never matches one shape of selection against the other shape of row", () => {
    // Both directions, because getting either wrong lights up the wrong row. Ignoring
    // the symbol for a portfolio selection would select every instrument row of the
    // same rule -- the same class of error as `events_for` needing
    // `IS NOT DISTINCT FROM` rather than `=`.
    const portfolio = { scope: "portfolio", rule: "dd" } as const;
    const instrument = { scope: "instrument", rule: "dd", symbol: "BTCUSDT" } as const;
    expect(isSelected(row({ symbol: "BTCUSDT" }), portfolio)).toBe(false);
    expect(isSelected(row({ symbol: null }), instrument)).toBe(false);
  });
});

describe("links carry the scope", () => {
  it("writes the account, the rule and the symbol", () => {
    expect(alertHref(row(), 2)).toBe("/alerts?account=2&rule=dd&symbol=BTCUSDT");
  });

  it("omits the account when it is the default", () => {
    // The boring half, and the half `holdings-view` had to grow a test for: only non-default
    // values are written, so a default view has a bare URL.
    expect(alertHref(row(), null)).toBe("/alerts?rule=dd&symbol=BTCUSDT");
    expect(listHref(null)).toBe("/alerts");
    expect(listHref(3)).toBe("/alerts?account=3");
  });

  it("addresses a portfolio-scoped row by its scope", () => {
    // This used to return the bare list, which was the page's honest way of saying the
    // row could not be opened. It can be now.
    expect(alertHref(row({ symbol: null }), 2)).toBe("/alerts?account=2&rule=dd&scope=portfolio");
    expect(alertHref(row({ symbol: null }), null)).toBe("/alerts?rule=dd&scope=portfolio");
  });

  it("round-trips: the href it writes is a selection that matches the row", () => {
    // The property the two functions have to share, asserted rather than assumed. A
    // link that does not select the row it came from is indistinguishable from a
    // broken link, and neither function alone can be wrong in a way a test of one
    // would catch.
    for (const r of [row(), row({ symbol: null, rule_key: "conc" })]) {
      const href = alertHref(r, 2);
      const params = new URLSearchParams(href.slice(href.indexOf("?")));
      const parsed = parseSelection(
        params.get("rule") ?? undefined,
        params.get("symbol") ?? undefined,
        params.get("scope") ?? undefined,
      );
      expect(parsed).not.toBeNull();
      expect(isSelected(r, parsed)).toBe(true);
    }
  });
});

describe("which account a rule is about", () => {
  it("is three answers, and the third is not the first", () => {
    // A portfolio rule spans every account, so there is nothing to name. An `account_id`
    // the server could not resolve is a broken reference. Rendering the second as the
    // first would tell a reader the rule watches everything -- the widest claim
    // available, from the least information.
    expect(accountLabel(row())).toEqual({ kind: "named", name: "Crypto exchange" });
    expect(accountLabel(row({ account_id: null, account_name: null }))).toEqual({
      kind: "none",
    });
    expect(accountLabel(row({ account_name: null }))).toEqual({
      kind: "unresolved",
      messageKey: "alerts.account.unresolved",
    });
  });

  it("names a key both catalogues carry", () => {
    const label = accountLabel(row({ account_name: null }));
    if (label.kind !== "unresolved") throw new Error("expected the unresolved answer");
    for (const locale of ["en", "zh"]) {
      const messages = JSON.parse(
        readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
      );
      expect(messages[label.messageKey], `${locale} is missing the key`).toBeTruthy();
    }
  });

  it("does not fall back to the portfolio stand-in", () => {
    // `subjectKey` and `accountLabel` answer different questions and a row can want both:
    // "whole portfolio" is about the *subject*, and an account is about the *rule*. A
    // portfolio-scoped row prints the first and not the second, which is the one
    // combination a `??` between them would get wrong.
    const portfolio = row({ symbol: null, account_id: null, account_name: null });
    expect(subjectKey(portfolio)).toBe("alerts.subject.portfolio");
    expect(accountLabel(portfolio).kind).toBe("none");
  });
});

describe("the absences that are not values", () => {
  it("gives a portfolio-scoped row its own subject token", () => {
    // Criterion 10. A blank cell reads as a lookup that failed and the rule key in the
    // symbol column reads as a symbol; neither is what a NULL instrument means.
    expect(subjectKey(row({ symbol: null }))).toBe("alerts.subject.portfolio");
    expect(subjectKey(row())).toBeNull();
  });

  it("tells a fire count of zero from no count at all", () => {
    // `{row.fired_today}` renders nothing for null and "0" for zero, so the distinction
    // survives by accident one way and is lost the other. An em dash is not a zero.
    expect(firedTodayLabel(row({ fired_today: 0 }))).toEqual({
      key: "alerts.fired.count",
      count: 0,
    });
    expect(firedTodayLabel(row({ fired_today: null }))).toEqual({ key: "alerts.fired.unknown" });
  });
});

describe("criterion 5, and the two label tables", () => {
  it("states that a resolved rule waits for the trading day", () => {
    expect(saysNoFurtherEvaluation(row({ state: "RESOLVED" }))).toBe(true);
    expect(saysNoFurtherEvaluation(row({ state: "OK" }))).toBe(false);
  });

  it("names the rule type and the reference, which are not implementation details", () => {
    expect(ruleTypeKey(row())).toBe("alerts.type.drawdown_from_ref");
    expect(referenceKey(row())).toBe("alerts.reference.prev_close");
    expect(referenceKey(row({ reference: "day_open" }))).toBe("alerts.reference.day_open");
  });

  it("tells a rule with no reference concept from one whose reference failed to read", () => {
    // `vol_normalized_drop` has no `ref` field at all, so nothing is missing and the cell is
    // genuinely empty. An em dash for both would make the first look broken.
    expect(referenceKey(row({ rule_type: "vol_normalized_drop", reference: null }))).toBeNull();
    expect(referenceKey(row({ rule_type: "drawdown_from_ref", reference: null }))).toBe(
      "alerts.reference.unreadable",
    );
  });

  it("falls back rather than printing a wire token", () => {
    expect(ruleTypeKey(row({ rule_type: "brand_new" }))).toBe("alerts.type.unknown");
    expect(ruleTypeKey(row({ rule_type: null }))).toBe("alerts.type.unreadable");
    expect(referenceKey(row({ reference: "brand_new" }))).toBe("alerts.reference.unknown");
    expect(notificationKey(row({ notification: "brand_new" }))).toBe(
      "alerts.notification.unknown",
    );
    expect(ackOutcomeKey("brand_new")).toBe("alerts.ack.unknown");
  });
});

describe("writing a rule", () => {
  // The three tables `lib/alerts-view.ts` mirrors by hand, because `openapi.json` types
  // `outcome` as a bare string. Hand-mirrored means it can drift, so every member is
  // pinned against both catalogues -- the only thing that catches a token the backend
  // added and nobody wrote a sentence for, which renders as the key on the page.
  const catalogues = ["en", "zh"].map((locale) => ({
    locale,
    messages: JSON.parse(
      readFileSync(new URL(`../messages/${locale}.json`, import.meta.url), "utf8"),
    ) as Record<string, string>,
  }));

  it("has a sentence for every create and retire outcome, in both catalogues", () => {
    for (const { locale, messages } of catalogues) {
      for (const outcome of [...RULE_CREATE_OUTCOMES, ...RULE_RETIRE_OUTCOMES]) {
        expect(messages[ruleOutcomeKey(outcome)], `${locale} ${outcome}`).toBeTruthy();
      }
      // The fallback matters more than the members: an outcome this build has never seen
      // is exactly the case where a blank sentence would read as "nothing happened".
      expect(messages[ruleOutcomeKey("something_new")], `${locale} fallback`).toBeTruthy();
      expect(messages["alerts.rule.outcome.unreachable"], `${locale} transport`).toBeTruthy();
    }
  });

  it("labels every option the form offers, in both catalogues", () => {
    for (const { locale, messages } of catalogues) {
      for (const type of CREATABLE_RULE_TYPES) {
        expect(messages[`alerts.rule.type.${type}`], `${locale} ${type}`).toBeTruthy();
      }
      for (const reference of CREATABLE_REFERENCES) {
        expect(messages[`alerts.rule.reference.${reference}`], `${locale} ${reference}`).toBeTruthy();
      }
      for (const metric of CREATABLE_METRICS) {
        expect(messages[`alerts.rule.metric.${metric}`], `${locale} ${metric}`).toBeTruthy();
      }
      for (const comparator of RULE_COMPARATORS) {
        expect(
          messages[`alerts.rule.comparator.${comparator}`],
          `${locale} ${comparator}`,
        ).toBeTruthy();
      }
    }
  });

  it("keeps a transport failure out of the outcome vocabulary", () => {
    // `unreachable` is what a server action writes when the API never answered, and it
    // deliberately is not a member: the API reporting a refusal and the API not
    // answering are different things, and one set holding both would let a page say
    // "that account is not yours" about a request that never arrived.
    const members: readonly string[] = [...RULE_CREATE_OUTCOMES, ...RULE_RETIRE_OUTCOMES];
    expect(members).not.toContain("unreachable");
    expect(ruleOutcomeKey("unreachable")).toBe("alerts.rule.outcome.unknown");
  });

  it("offers only rules the engine can evaluate", () => {
    // The schema admits four types and eight metrics; these are what `capability` calls
    // evaluated. A form offering the rest would write rules the worker skips every
    // minute and the page renders as watched.
    expect(CREATABLE_RULE_TYPES).toHaveLength(2);
    expect(CREATABLE_METRICS).toHaveLength(6);
    expect(CREATABLE_REFERENCES).not.toContain("trailing_high_n");
  });

  it("says which rules are about one account", () => {
    expect(fansOutOverInstruments("drawdown_from_ref")).toBe(true);
    expect(fansOutOverInstruments("metric_threshold")).toBe(false);
    // An unknown type fans out, matching `domain/alert_engine.fans_out_over_instruments`:
    // over-showing beats claiming a portfolio scope nobody wrote.
    expect(fansOutOverInstruments("vol_normalized_drop")).toBe(true);
  });

  it("agrees with the backend about which metric is a percentage", () => {
    // Mirrors `domain/alert_rules.METRIC_IS_PERCENT`. An HHI of 0.19 is the number people
    // quote, so asking for it as a percentage is how somebody writes 19 and gets a rule
    // that never fires.
    expect(METRIC_IS_PERCENT.hhi).toBe(false);
    expect(METRIC_IS_PERCENT.avg_pairwise_corr).toBe(false);
    expect(METRIC_IS_PERCENT.top1_weight).toBe(true);
    expect(Object.keys(METRIC_IS_PERCENT).sort()).toEqual([...CREATABLE_METRICS].sort());
  });
});

describe("drawdownDefault: the one thing that reads the risk number", () => {
  const mine = { value: 25, attributable: true };

  it("starts the field on the user's own figure", () => {
    expect(drawdownDefault(mine, true)).toBe("25");
  });

  it("leaves the field empty for a number nobody chose", () => {
    // `ATTRIBUTABLE` on a third surface. Pre-filling a system fallback invites somebody
    // to accept it, which turns "we made this up so something could be read" into "you
    // chose this" -- the exact conversion `domain/preferences` exists to prevent.
    expect(drawdownDefault({ value: 20, attributable: false }, true)).toBeNull();
  });

  it("gives a portfolio-scoped rule nothing, whatever the preference says", () => {
    // Two of the six metrics are a bare ratio, so 25 in that field is a rule that can
    // never fire -- and a control whose activation cannot succeed is this page's
    // standing refusal.
    expect(drawdownDefault(mine, false)).toBeNull();
  });

  it("answers null for a missing preference and for one that is not a number", () => {
    expect(drawdownDefault(null, true)).toBeNull();
    expect(drawdownDefault({ value: "moderate", attributable: true }, true)).toBeNull();
  });
});
