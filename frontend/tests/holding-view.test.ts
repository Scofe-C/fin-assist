import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import type { components } from "../lib/api-types";
import type { Bars } from "../lib/holding-view";
import {
  FOLD_EFFECTS,
  HOLDINGS_PATH,
  REVERSIBLE_EFFECTS,
  ROW_STATE_KEYS,
  SCOPE_REFUSALS,
  canReverse,
  costBaseline,
  foldEffectKey,
  holdingHref,
  holdingUnavailableKey,
  inactiveNoticeKey,
  offendingRows,
  priceSeries,
  rowAccessibleName,
  txnFlagKey,
} from "../lib/holding-view";
import { UNAVAILABLE_KINDS } from "../lib/pnl-view";

type PositionRow = components["schemas"]["PositionRowOut"];
type TxnRow = components["schemas"]["TxnRowOut"];

/**
 * Typed against the generated wire shape rather than cast, so a field added to
 * `PositionRowOut` fails this fixture instead of being silently absent from it.
 */
const row = (over: Partial<PositionRow>): PositionRow => ({
  symbol: "AAPL",
  exchange: "XNAS",
  currency: "USD",
  quantity: "224",
  avg_cost: "250.55",
  cost_basis: "56123.2",
  realized_pnl: "0",
  total_fees: "1",
  first_acquired: "2023-11-21",
  last_txn_date: "2026-01-14",
  price: "305.59",
  price_as_of: "2026-08-17T20:00:00+00:00",
  price_source: "live",
  price_provider: "alpaca",
  price_age_seconds: 12,
  freshness: "fresh",
  market_value: "68452.16",
  unrealized: "12328.96",
  unrealized_pct: "0.2196",
  weight: "0.32",
  cost_share: "0.32",
  unavailable_reason: null,
  fx_rate: null,
  fx_rate_date: null,
  ...over,
});

const txn = (over: Partial<TxnRow>): TxnRow => ({
  txn_id: 12,
  account_id: 1,
  trade_date: "2026-01-14",
  kind: "buy",
  fold_effect: "increases_position",
  stops_the_fold: false,
  reverses_txn_id: null,
  quantity: "30",
  price: "183.14",
  fee: "0",
  currency: "USD",
  split_ratio: null,
  ...over,
});

/** Echo the key and its parameters, so a test can see which sentence was chosen. */
const t = (key: string, params?: Record<string, string | number>): string =>
  params === undefined ? key : `${key}(${JSON.stringify(params)})`;

describe("holdingHref", () => {
  it("carries the scope, so moving pages does not change what the figures are about", () => {
    // The rule `scopeHref` already applies to the nav links. A reader who narrowed to
    // Retirement and clicked a row must not land on a combined-view page showing a quantity
    // summed over three accounts under the same symbol.
    expect(holdingHref("AAPL", 2)).toBe("/holdings/AAPL?account=2");
  });

  it("writes no parameter for the combined view", () => {
    // The boring half, and the one that would silently break: a `?account=null` in the URL
    // would round-trip to an unknown scope on every link.
    expect(holdingHref("AAPL", null)).toBe("/holdings/AAPL");
  });

  it("encodes a symbol that is not URL-safe", () => {
    // The seeded set holds `6098.HK`, and `page-portfolio.md`'s own banner example names it.
    // A dot survives unencoded; the assertion that matters is that encoding happens at all,
    // so a symbol with a slash or a hash in it cannot break the route.
    expect(holdingHref("BRK/B", null)).toBe(`${HOLDINGS_PATH}/BRK%2FB`);
  });
});

describe("rowAccessibleName", () => {
  it("names the display state and not the wire's freshness", () => {
    // The state a screen reader needs is the five-rendering one. This row is `fresh` on the
    // wire and has no market value -- a current price in a currency with no rate -- which is
    // exactly the case where nothing else on the row explains the missing figures.
    const name = rowAccessibleName(row({ market_value: null, unrealized: null }), t);
    expect(name).toContain("no_fx_rate");
    expect(name).not.toContain("state.fresh");
  });

  it("distinguishes the two states that both mean there is no figure", () => {
    // `unavailable` had a price and it is too old to present as current; `missing` never had
    // one. The brief forbids collapsing them by name, and a listener has no column to fall
    // back on.
    const unavailable = rowAccessibleName(row({ freshness: "unavailable" }), t);
    const missing = rowAccessibleName(row({ freshness: "missing", price: null }), t);
    expect(unavailable).not.toBe(missing);
  });

  it("carries the symbol and the quantity as well as the state", () => {
    const name = rowAccessibleName(row({}), t);
    expect(name).toContain("AAPL");
    expect(name).toContain("224");
  });
});

describe("ROW_STATE_KEYS", () => {
  it("has a distinct key for every one of the five renderings", () => {
    // A shared key would make two states sound identical, which is the collapse the brief
    // forbids arriving through the accessibility layer instead of the visual one.
    const keys = Object.values(ROW_STATE_KEYS);
    expect(new Set(keys).size).toBe(keys.length);
    expect(keys.length).toBe(5);
  });
});

describe("SCOPE_REFUSALS", () => {
  it("spells the two subject refusals the way the P&L endpoint already does", () => {
    // One fact, however many endpoints are asked it. A second spelling would be the shape
    // this codebase has paid for with `data_quality.stale`, `_known_entities`, `NO_SEQ` and
    // the two staleness tables.
    for (const kind of SCOPE_REFUSALS) {
      expect(UNAVAILABLE_KINDS as readonly string[]).toContain(kind);
    }
  });

  it("keeps the two apart, because they send a reader to different places", () => {
    // Told their MSFT does not exist, somebody scoped to Retirement hunts a data defect.
    // Told it is not held in this scope, they reach for the switcher.
    expect(holdingUnavailableKey("unknown_symbol")).not.toBe(
      holdingUnavailableKey("not_held_in_scope"),
    );
  });

  it("gets its own sentences rather than reusing the chart's", () => {
    // The tokens are shared and the copy is not: "the series could not be drawn for NVDA" is
    // the wrong sentence on a page that is *about* NVDA.
    expect(holdingUnavailableKey("unknown_symbol")).toBe("holding.unavailable.unknown_symbol");
    expect(holdingUnavailableKey("unknown_symbol")).not.toContain("pnl.");
  });

  it("falls back rather than rendering an unrecognised token on the page", () => {
    expect(holdingUnavailableKey("something_new")).toBe("holding.unavailable.body");
    expect(holdingUnavailableKey(null)).toBe("holding.unavailable.body");
  });
});

describe("foldEffectKey and txnFlagKey", () => {
  it("gives each of the nine effects its own sentence", () => {
    const keys = FOLD_EFFECTS.map((effect) => foldEffectKey(txn({ fold_effect: effect })));
    expect(new Set(keys).size).toBe(FOLD_EFFECTS.length);
    expect(FOLD_EFFECTS.length).toBe(9);
  });

  it("flags nothing on a row the fold applies", () => {
    // The boring half. A `txnFlagKey` that always returned a flag would pass every assertion
    // below and put `no rule` on every row in the table.
    expect(txnFlagKey(txn({}))).toBeNull();
    expect(txnFlagKey(txn({ fold_effect: "income_only" }))).toBeNull();
  });

  it("uses two different flags for the two reasons a row stops the fold", () => {
    // A kind nobody has written a rule for needs a rule written. A correction whose target
    // is not in this ledger needs somebody to find the row it points at -- a reader sent to
    // write a folding rule for `sell` would find one already there.
    const noRule = txnFlagKey(txn({ fold_effect: "no_rule", stops_the_fold: true }));
    const unmatched = txnFlagKey(
      txn({ fold_effect: "unmatched_reversal", stops_the_fold: true, reverses_txn_id: 404 }),
    );
    expect(noRule).toBe("txn.flag.no_rule");
    expect(unmatched).toBe("txn.flag.unmatched_reversal");
    expect(noRule).not.toBe(unmatched);
  });

  it("flags neither half of a matched correction", () => {
    // The visible half of Unit 42. Both rows are gone from the figures and nothing about
    // either needs dealing with, so a flag would mark a row as a problem when the mechanism
    // worked -- and the Effect column plus the id it names already say what happened.
    expect(
      txnFlagKey(txn({ fold_effect: "reversal", stops_the_fold: false, reverses_txn_id: 3 })),
    ).toBeNull();
    expect(txnFlagKey(txn({ fold_effect: "reversed", stops_the_fold: false }))).toBeNull();
  });

  it("reads the backend's verdict rather than deriving it from the effect", () => {
    // `stops_the_fold` comes from `domain/ledger.stops_the_fold`, so there is one producer
    // across both languages. A frontend that recomputed it from a list of effects would be
    // the fifth instance of the shape ARCHITECTURE's cross-block table tracks.
    expect(txnFlagKey(txn({ fold_effect: "no_rule", stops_the_fold: false }))).toBeNull();
  });
});

describe("canReverse", () => {
  it("offers a correction on each of the four effects the fold applies", () => {
    for (const effect of REVERSIBLE_EFFECTS) {
      expect(canReverse(txn({ fold_effect: effect })), effect).toBe(true);
    }
    expect(REVERSIBLE_EFFECTS.length).toBe(5);
  });

  it("offers nothing on a row that has already been corrected", () => {
    // Migration 027 makes a second correction unwritable, so a button here would be a
    // press with a refusal at the end of it -- and worse, it would suggest the first
    // correction had not taken.
    expect(canReverse(txn({ fold_effect: "reversed", stops_the_fold: false }))).toBe(false);
  });

  it("offers nothing on a correction, matched or not", () => {
    // Correcting a correction is refused at the write door: chains turn pair removal from
    // one scan into a graph walk, and order-independence is the whole benefit removal
    // bought. An unmatched one is a problem to investigate rather than one to undo.
    expect(
      canReverse(txn({ fold_effect: "reversal", stops_the_fold: false, reverses_txn_id: 3 })),
    ).toBe(false);
    expect(
      canReverse(
        txn({ fold_effect: "unmatched_reversal", stops_the_fold: true, reverses_txn_id: 404 }),
      ),
    ).toBe(false);
  });

  it("offers nothing on a kind the fold has no rule for", () => {
    // `mirror_of` raises outside `REVERSIBLE_KINDS`, so the backend would answer
    // `unsupported_target_kind`. Pair removal would in fact work on these and that
    // extension is deliberately not taken -- so the button must not claim it was.
    expect(
      canReverse(txn({ kind: "transfer_in", fold_effect: "no_rule", stops_the_fold: true })),
    ).toBe(false);
  });

  it("covers every effect exactly once between correctable and not", () => {
    // The closed-set assertion. A ninth effect added to `FOLD_EFFECTS` without a decision
    // about whether it is correctable would silently fall to `false`, which is the safe
    // answer and still an undecided one -- this is where that gets noticed.
    const correctable = FOLD_EFFECTS.filter((effect) => canReverse(txn({ fold_effect: effect })));
    expect(correctable).toEqual([...REVERSIBLE_EFFECTS]);
  });
});

describe("offendingRows", () => {
  it("counts every row that stopped the fold, not the first", () => {
    // Naming one would imply fixing it is enough. A ledger can hold several.
    const rows = [
      txn({ txn_id: 1 }),
      txn({ txn_id: 2, kind: "transfer_in", fold_effect: "no_rule", stops_the_fold: true }),
      txn({ txn_id: 3, kind: "fee", fold_effect: "no_rule", stops_the_fold: true }),
    ];
    expect(offendingRows(rows).map((r) => r.txn_id)).toEqual([2, 3]);
  });

  it("is empty on a ledger that folds", () => {
    expect(offendingRows([txn({}), txn({ txn_id: 2 })])).toEqual([]);
  });
});

describe("the catalogues", () => {
  const catalogue = (locale: string): Record<string, string> =>
    JSON.parse(
      fs.readFileSync(path.join(__dirname, "..", "messages", `${locale}.json`), "utf8"),
    );

  it("has copy for every token this module can emit, in both locales", () => {
    // `holdingUnavailableKey` and `foldEffectKey` fall back rather than rendering a key on
    // the page, so a missing message is invisible in the browser -- which makes this the only
    // place it can fail loudly. Same reason `tests/pnl-view.test.ts` pins its own set.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      for (const kind of [...SCOPE_REFUSALS, "anything_else"]) {
        expect(messages[holdingUnavailableKey(kind)], `${locale} ${kind}`).toBeTruthy();
      }
      for (const effect of FOLD_EFFECTS) {
        const row = txn({ fold_effect: effect });
        expect(messages[foldEffectKey(row)], `${locale} ${effect}`).toBeTruthy();
      }
      for (const key of Object.values(ROW_STATE_KEYS)) {
        expect(messages[key], `${locale} ${key}`).toBeTruthy();
      }
      for (const key of [
        "txn.flag.no_rule",
        "txn.flag.unmatched_reversal",
        "txn.reverse.action",
        "txn.reverse.title",
        "holdings.row.label",
      ]) {
        expect(messages[key], `${locale} ${key}`).toBeTruthy();
      }
    }
  });

  it("states the average-cost method in both locales", () => {
    // Acceptance criterion 1 wants this line present in every state. A locale missing it
    // would drop the whole explanation for the page's most-questioned figure, and the
    // catalogue gate only checks that keys match -- not that this particular one exists.
    for (const locale of ["en", "zh"]) {
      expect(catalogue(locale)["holding.method"], locale).toBeTruthy();
    }
  });
});

describe("the row-wide hit area", () => {
  it("is a stretched pseudo-element, so one row is one tab stop", () => {
    // Read off the stylesheet rather than asserted in prose, the `tokens.test.ts` trick: a
    // `<tr>` cannot be wrapped in an anchor and a link per cell would make one row eight tab
    // stops reading eight fragments, so the whole pattern depends on this rule existing.
    const css = fs.readFileSync(path.join(__dirname, "..", "app", "globals.css"), "utf8");
    expect(css).toContain(".row-link::after");
    expect(css).toMatch(/\.row-link::after\s*\{[^}]*position:\s*absolute/);
    expect(css).toMatch(/\.row-link::after\s*\{[^}]*inset:\s*0/);
  });
});

describe("costBaseline", () => {
  // Only two fields are read, so the rest is not invented: a fixture carrying a whole
  // realistic row would invite a later test to assert against a field this function
  // cannot see.
  const row = (kind: string, day: string) =>
    ({ kind, trade_date: day }) as unknown as TxnRow;
  const split = (day: string) => row("split", day);
  const buy = (day: string) => row("buy", day);

  it("draws the average cost when nothing adjusted the shares", () => {
    const got = costBaseline({ avgCost: "92.39", quantity: "130", txns: [buy("2026-01-14")], from: "2025-08-30" });
    expect(got).toEqual({ kind: "shown", value: "92.39" });
  });

  it("withholds it across a split, and withholds only it", () => {
    // NVDA's real 10:1 of 2024-06-10. The raw series drops from 1208.88 to 121.79 that
    // day and the average cost is post-split, so drawing 92.39 across the window says the
    // position was deeply underwater for eight months. It was not: the prices are right
    // and the average is right, and the comparison is what is wrong.
    const got = costBaseline({
      avgCost: "92.39",
      quantity: "130",
      txns: [split("2024-06-10"), buy("2023-11-21")],
      from: "2023-08-30",
    });
    expect(got).toEqual({ kind: "withheld", reason: "split_in_window" });
  });

  it("draws it again once the window starts after the split", () => {
    // The same ledger, a shorter range. Nothing about the position changed; the window
    // did, which is the whole point of deciding this per window rather than per holding.
    const got = costBaseline({
      avgCost: "92.39",
      quantity: "130",
      txns: [split("2024-06-10"), buy("2023-11-21")],
      from: "2025-08-30",
    });
    expect(got).toEqual({ kind: "shown", value: "92.39" });
  });

  it("says nothing rather than zero when there is no position or no window", () => {
    // Absent is not a withholding: nothing objected, there is simply no average. The two
    // read differently under the chart and a reader has to be able to tell them apart.
    expect(costBaseline({ avgCost: null, quantity: "130", txns: [], from: "2025-01-01" })).toEqual({
      kind: "absent",
    });
    expect(costBaseline({ avgCost: "1", quantity: "130", txns: [], from: null })).toEqual({ kind: "absent" });
  });
});

describe("priceSeries", () => {
  it("maps closes onto the one field plotSeries reads", () => {
    // `plotSeries` returns null below two points, so a wrong field name would render as
    // an empty chart rather than as an error.
    const bars = {
      points: [
        { day: "2026-08-27", close: "180.10" },
        { day: "2026-08-28", close: "181.55" },
      ],
    } as Bars;
    expect(priceSeries(bars)).toEqual([
      { day: "2026-08-27", value: "180.10" },
      { day: "2026-08-28", value: "181.55" },
    ]);
  });
});

describe("costBaseline, on a position that is not there", () => {
  it("draws nothing for a closed holding rather than a line at zero", () => {
    // KO in the demo ledger: bought, fully sold, quantity 0 and therefore average cost
    // 0.00. Zero is not a price anything traded at, so a line on the axis and a sentence
    // reading "your average cost is 0.00" are both claims nobody made. Found on the page.
    const got = costBaseline({
      avgCost: "0",
      quantity: "0",
      txns: [],
      from: "2025-08-30",
    });
    expect(got).toEqual({ kind: "absent" });
  });

  it("reads zero without parsing it as a number", () => {
    // `lib/money.ts` is the only module allowed to turn a decimal string into a number,
    // so the shapes the backend actually serializes have to be recognised as text.
    for (const zero of ["0", "0.00", "-0", " 0 ", "0.000000"]) {
      expect(
        costBaseline({ avgCost: "1", quantity: zero, txns: [], from: "2025-01-01" }),
      ).toEqual({ kind: "absent" });
    }
    expect(
      costBaseline({ avgCost: "1", quantity: "0.47", txns: [], from: "2025-01-01" }),
    ).toEqual({ kind: "shown", value: "1" });
  });
});

describe("an instrument that is switched off", () => {
  it("is a label rather than a refusal", () => {
    // The decision this unit turned on. A refusal would hide a position, and the
    // /holdings row linking here would link to a page saying the instrument does not
    // exist -- a row that navigates somewhere its destination denies.
    expect(inactiveNoticeKey(false)).toBe("holding.inactive");
    expect(SCOPE_REFUSALS as readonly string[]).not.toContain("instrument_inactive");
    expect(UNAVAILABLE_KINDS as readonly string[]).not.toContain("instrument_inactive");
  });

  it("says nothing for an active instrument, or where there is no instrument", () => {
    // `null` is the `unknown_symbol` refusal: there is no row to be switched off, and a
    // sentence about one would be a claim about something that does not exist.
    expect(inactiveNoticeKey(true)).toBeNull();
    expect(inactiveNoticeKey(null)).toBeNull();
    expect(inactiveNoticeKey(undefined)).toBeNull();
  });

  it("has copy in both catalogues", () => {
    for (const locale of ["en", "zh"]) {
      const messages = JSON.parse(
        fs.readFileSync(path.join(__dirname, "..", "messages", `${locale}.json`), "utf8"),
      ) as Record<string, string>;
      expect(messages["holding.inactive"], `${locale} holding.inactive`).toBeTruthy();
    }
  });
});
