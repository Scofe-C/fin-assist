import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import type { components } from "../lib/api-types";
import { divergingWidth, largestMagnitude, plotSeries } from "../lib/money";
import {
  DEFAULT_RANGE,
  RANGES,
  UNAVAILABLE_KINDS,
  basisKey,
  isMinuteResolution,
  isRange,
  parseRange,
  parseSymbol,
  plotInput,
  pnlHref,
  showsContribution,
  tickLabel,
  tooShortKey,
  unavailableKey,
  windowKey,
  withheldKey,
} from "../lib/pnl-view";

/**
 * The P&L block's two pure halves: which window is in force, and the geometry of the line.
 *
 * The geometry lives in `lib/money.ts` because a coordinate out of a decimal string is a
 * number, and these assertions are the reason that placement is testable at all --
 * `vitest.config.ts` is node-only, so an SVG built inside a component could not be checked.
 */

describe("parseRange", () => {
  it("defaults with no parameter", () => {
    expect(parseRange({})).toBe(DEFAULT_RANGE);
  });

  it("reads a known range and falls back on an unknown one", () => {
    expect(parseRange({ range: "1Y" })).toBe("1Y");
    expect(parseRange({ range: "3Y" })).toBe(DEFAULT_RANGE);
  });

  it("does not offer 1H, and treats it as any other unknown value", () => {
    // The reversal, pinned. `1H` was a live segment reporting its own refusal, on the rule
    // that a `disabled` control says nothing -- but that rule is about a refusal a reader
    // might see lifted, and this one is unconditional in `services/portfolio`. A control
    // whose every activation does nothing cannot be told from a broken one. The backend is
    // unchanged and still answers the range; nothing here asks it any more.
    expect(isRange("1H")).toBe(false);
    expect(parseRange({ range: "1H" })).toBe(DEFAULT_RANGE);
  });

  it("still offers 1D, whose refusal is per request", () => {
    // The asymmetry that makes the line above a decision rather than a cull: `1D` refuses
    // when no stored UTC day covers every holding, which a backfill fixes -- and did.
    expect(isRange("1D")).toBe(true);
  });

  it("takes the first of a repeated parameter", () => {
    expect(parseRange({ range: ["1W", "1Y"] })).toBe("1W");
  });
});

describe("pnlHref", () => {
  it("writes nothing for the default range", () => {
    expect(pnlHref("/", null, DEFAULT_RANGE)).toBe("/");
  });

  it("writes the range and carries the scope", () => {
    expect(pnlHref("/", null, "1Y")).toBe("/?range=1Y");
    expect(pnlHref("/", 3, "1Y")).toBe("/?account=3&range=1Y");
    expect(pnlHref("/", 3, DEFAULT_RANGE)).toBe("/?account=3");
  });

  it("carries the subject beside the other two, in one fixed order", () => {
    // Shell, then subject, then presentation. The order is asserted because two controls
    // build these and a reader comparing two URLs should not have to sort the parameters.
    expect(pnlHref("/", 3, "1Y", "AAPL")).toBe("/?account=3&symbol=AAPL&range=1Y");
    expect(pnlHref("/", null, DEFAULT_RANGE, "AAPL")).toBe("/?symbol=AAPL");
  });

  it("keeps the subject when the range changes, and the range when the subject does", () => {
    // The defect this prevents is the one the Ask rail already paid for: a control that
    // resets another dimension silently changes what the figures are about. Here it would
    // be worse than losing a preference -- pressing `1Y` while looking at NVDA would
    // relabel the line as the whole portfolio with nothing on screen saying so.
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("symbol=NVDA");
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("range=1W");
    expect(pnlHref("/", 2, "1W", "NVDA")).toContain("account=2");
  });

  it("escapes a symbol rather than pasting it into a query string", () => {
    // `instrument.display_symbol` holds `6098.HK` today and nothing stops a later one
    // carrying a character with meaning in a URL.
    expect(pnlHref("/", null, DEFAULT_RANGE, "A&B")).toBe("/?symbol=A%26B");
  });
});

describe("parseSymbol", () => {
  it("is null with no parameter, and null for an empty one", () => {
    expect(parseSymbol({})).toBeNull();
    // `?symbol=` is a parameter carrying no scope, which is the portfolio. Passing `""`
    // to the backend would earn a refusal about nothing.
    expect(parseSymbol({ symbol: "" })).toBeNull();
    expect(parseSymbol({ symbol: "   " })).toBeNull();
  });

  it("does NOT validate against a known set, unlike parseRange", () => {
    // The asymmetry is the design and this is the assertion that pins it. A range is a
    // preference, so an unknown one falls back to the default. A scope is what the figures
    // are about, so an unknown one is passed through for the backend to refuse **by name**
    // -- it distinguishes "never existed" from "held in another account", and the frontend
    // cannot. Falling back here would draw the whole portfolio under a heading naming one
    // holding, which is the one outcome worse than an error.
    expect(parseSymbol({ symbol: "NOT-A-SYMBOL" })).toBe("NOT-A-SYMBOL");
    expect(parseRange({ range: "NOT-A-RANGE" })).toBe(DEFAULT_RANGE);
  });

  it("takes the first of a repeated parameter, like parseRange", () => {
    expect(parseSymbol({ symbol: ["AAPL", "MSFT"] })).toBe("AAPL");
  });
});

type Pnl = components["schemas"]["PnlOut"];

// Typed against the generated wire shape rather than cast, so a field added to `PnlOut`
// fails this fixture instead of being silently absent from it. Shared by the three describe
// blocks below.
const pnl = (over: Partial<Pnl>): Pnl => ({
  range: "1M",
  symbol: null,
  resolution: "daily",
  available: true,
  unavailable_kind: null,
  unavailable_reason: null,
  base_currency: "USD",
  start: "2026-07-18",
  end: "2026-08-17",
  withheld_days: 0,
  incomplete: [],
  points: [],
  contributions: [{ symbol: "AAPL", exchange: "XNAS", amount: "-10", held_at_start: true }],
  ...over,
});

describe("showsContribution", () => {
  it("renders for the portfolio", () => {
    expect(showsContribution(pnl({}))).toBe(true);
  });

  it("is hidden for a single instrument, because that bar is a tautology", () => {
    // Scoped to one holding it contributed the whole change by construction: one full-width
    // bar whose figure equals the line's. A reader would read the agreement of two blocks
    // as corroboration when it is an identity.
    expect(showsContribution(pnl({ symbol: "AAPL" }))).toBe(false);
  });

  it("is hidden when the window itself was withheld, or when nothing contributed", () => {
    expect(showsContribution(pnl({ available: false }))).toBe(false);
    expect(showsContribution(pnl({ contributions: [] }))).toBe(false);
  });
});

describe("resolution", () => {
  const daily = pnl({});
  const minute = pnl({ resolution: "minute" });

  it("reads the backend's word rather than inferring it from the range", () => {
    // The same rule `unavailableKey` follows. A client deriving the resolution from
    // `range === "1D"` would be re-deriving a backend decision in the UI, and would be wrong
    // the first time a second intraday range exists.
    expect(isMinuteResolution(minute)).toBe(true);
    expect(isMinuteResolution(daily)).toBe(false);
    expect(isMinuteResolution(pnl({ range: "1D" }))).toBe(false);
  });

  it("heads a session with its date and a daily window with nothing", () => {
    // The x axis is the window now: its first and last labels are `start` and `end`, so a
    // heading repeating them printed the same two dates twice. A minute chart's labels are
    // times of day, so its heading is the only thing naming the day and it stays -- deleting
    // both would have removed a date from the page rather than a repetition.
    expect(windowKey(minute)).toBe("pnl.session");
    expect(windowKey(daily)).toBeNull();
  });

  it("counts withheld minutes as minutes, not as days", () => {
    expect(withheldKey(minute)).not.toBe(withheldKey(daily));
  });

  it("does not say a minute series came from daily closes", () => {
    // The panel said "from daily closes" for every portfolio-scoped answer, including the
    // minute one Unit 22 added -- a subtitle asserting a source the points contradict.
    expect(basisKey(minute)).not.toBe(basisKey(daily));
  });
});

describe("unavailableKey", () => {
  it("gives 1H and 1D different sentences", () => {
    // The collapse this replaced: one shared `pnl.unavailable.intraday`, which told a
    // reader "not collected yet" about a refusal no backfill can lift. `1D` needs minute
    // bars that Alpaca serves; `1H` needs a market trading in the hour, and a portfolio
    // holding a 24-hour pair and a US equity cannot have one for both.
    expect(unavailableKey("intraday_hour")).not.toBe(unavailableKey("intraday_session"));
  });

  it("gives a missing instrument and one held elsewhere different sentences", () => {
    // Telling somebody who narrowed to one account that their holding does not exist sends
    // them to look for a data defect instead of at the account switcher.
    expect(unavailableKey("unknown_symbol")).not.toBe(unavailableKey("not_held_in_scope"));
  });

  it("falls back to a generic sentence rather than rendering a key", () => {
    // A message key on the page is worse than a vaguer sentence. The catalogue test below
    // is where an unknown kind is supposed to fail loudly.
    expect(unavailableKey("something_new")).toBe("pnl.unavailable.body");
    expect(unavailableKey(null)).toBe("pnl.unavailable.body");
  });

  it("names a distinct key for every kind, so no two collapse", () => {
    const keys = UNAVAILABLE_KINDS.map(unavailableKey);
    expect(new Set(keys).size).toBe(UNAVAILABLE_KINDS.length);
  });
});

describe("the catalogue covers every range", () => {
  const messages = (locale: string) =>
    JSON.parse(
      readFileSync(join(process.cwd(), "messages", `${locale}.json`), "utf8")
    ) as Record<string, string>;

  it("has a label for each one in both locales", () => {
    // The control renders `pnl.range.${value}`, and a missing key renders as the key --
    // visible, greppable, and not something to find by looking at the page.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const range of RANGES) {
        expect(catalogue[`pnl.range.${range}`], `${locale} ${range}`).toBeTruthy();
      }
    }
  });

  it("has a sentence for every refusal kind, in both locales", () => {
    // This is where a kind added to the backend's closed set has to be noticed. The
    // fallback in `unavailableKey` keeps a key off the page at runtime, which means a new
    // kind would otherwise ship as a vague sentence nobody meant to write -- so the
    // loudness lives here rather than there.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const kind of UNAVAILABLE_KINDS) {
        expect(catalogue[unavailableKey(kind)], `${locale} ${kind}`).toBeTruthy();
      }
      expect(catalogue["pnl.unavailable.body"], `${locale} fallback`).toBeTruthy();
      expect(catalogue["pnl.subject.label"], locale).toBeTruthy();
      expect(catalogue["pnl.subject.all"], locale).toBeTruthy();
      // Both resolutions' labels, and the caveat only the minute one renders.
      for (const key of ["pnl.session", "pnl.withheld", "pnl.withheld.minutes", "pnl.minute.note"]) {
        expect(catalogue[key], `${locale} ${key}`).toBeTruthy();
      }
    }
  });

  it("keeps the {symbol} placeholder on the two sentences that name one", () => {
    // A refusal about a scope that does not say which scope is a refusal a reader cannot
    // act on. `check_message_catalogues.py` guards that the two locales agree on
    // placeholders; this guards that the placeholder is there at all.
    for (const locale of ["en", "zh"]) {
      const catalogue = messages(locale);
      for (const kind of ["unknown_symbol", "not_held_in_scope"]) {
        expect(catalogue[unavailableKey(kind)], `${locale} ${kind}`).toContain("{symbol}");
      }
    }
  });
});

describe("plotSeries", () => {
  const daily = (points: readonly (readonly [string, string])[]) =>
    plotSeries(
      { kind: "daily", points: points.map(([day, value]) => ({ day, value })) },
      100,
      50
    );
  const minute = (points: readonly (readonly [string, string])[]) =>
    plotSeries(
      { kind: "minute", points: points.map(([at, value]) => ({ at, value })) },
      100,
      50
    );

  it("needs at least two points", () => {
    expect(daily([])).toBeNull();
    // One observation is not a series, and a straight line through it would read as a flat
    // window rather than as a single measurement.
    expect(daily([["2026-08-01", "1"]])).toBeNull();
  });

  it("throws on a malformed value rather than skipping it or drawing it", () => {
    // Two wrong answers avoided at once. Skipping the point would shift every later x
    // coordinate; treating it as zero would draw a crash. A figure our own backend
    // serialized wrongly is a defect, and this module fails loudly on one.
    expect(() =>
      daily([
        ["2026-08-01", "1"],
        ["2026-08-02", "oops"],
      ])
    ).toThrow();
  });

  it("leaves a gap where a day is missing, instead of closing it up", () => {
    // The whole argument for an x axis carrying time. These three points span four days, so
    // the middle one sits a quarter of the way across -- at index positions it would sit at
    // the halfway mark and the line would claim a movement that took three days took one.
    const plot = daily([
      ["2026-08-01", "0"],
      ["2026-08-02", "10"],
      ["2026-08-05", "20"],
    ]);
    expect(plot?.xScale).toBe("time");
    expect(plot?.path.split("L")[1].startsWith("25.00,")).toBe(true);
    expect(plot?.path).not.toContain("50.00,");
  });

  it("projects minutes by their real interval", () => {
    const plot = minute([
      ["2026-08-24T10:00:00+00:00", "0"],
      ["2026-08-24T10:01:00+00:00", "10"],
      ["2026-08-24T10:05:00+00:00", "20"],
    ]);
    expect(plot?.xScale).toBe("time");
    expect(plot?.path.split("L")[1].startsWith("20.00,")).toBe(true);
  });

  it("falls back to index positions AND drops every x tick when a stamp is unreadable", () => {
    // Both halves are the assertion. A degraded axis still draws -- a broken timestamp is
    // not worth losing the shape of a month over -- but labels under it would assert a
    // spacing that is not there, which is worse than the unlabelled axis this replaced.
    const plot = daily([
      ["2026-08-01", "0"],
      ["nonsense", "10"],
      ["2026-08-05", "20"],
    ]);
    expect(plot?.xScale).toBe("index");
    expect(plot?.xTicks).toEqual([]);
    expect(plot?.path).toContain("50.00,");
  });

  it("rejects a date that does not exist, rather than sliding it into March", () => {
    // `Date.parse` answers 2026-03-02 for 2026-02-30, so the round trip is the check. Without
    // it a malformed day would be projected as a real one and the gap would be silent.
    const plot = daily([
      ["2026-02-28", "0"],
      ["2026-02-30", "10"],
    ]);
    expect(plot?.xScale).toBe("index");
  });

  it("fills to the frame, in one colour only, when zero is off the domain", () => {
    // Two claims, and `zeroY` is what tells them apart. Anchored at zero a fill's height is
    // a quantity -- distance from break-even -- and both halves come back to be clipped
    // apart. Anchored at the frame it is a region tint saying the whole window was a gain,
    // which is only honest beside a labelled y axis: the reader has to be able to see the
    // floor is 55,000 and not nothing.
    const plot = daily([
      ["2026-08-01", "100"],
      ["2026-08-02", "200"],
    ]);
    expect(plot?.zeroY).toBeNull();
    // Every value is a gain, so the loss colour must not appear anywhere on this chart.
    expect(plot?.areaBelow).toBeNull();
    expect(plot?.areaAbove?.startsWith("M0.00,50.00")).toBe(true);
    expect(plot?.areaAbove?.endsWith("L100.00,50.00Z")).toBe(true);
  });

  it("uses the loss colour, and only that one, for a window entirely below zero", () => {
    const plot = daily([
      ["2026-08-01", "-200"],
      ["2026-08-02", "-100"],
    ]);
    expect(plot?.zeroY).toBeNull();
    expect(plot?.areaAbove).toBeNull();
    expect(plot?.areaBelow).toBeTruthy();
  });

  it("gives a window flat at exactly zero no fill of either colour", () => {
    // Break-even is not a gain of nothing and not a loss of nothing. Whichever colour this
    // took would be a claim about direction where there is no direction.
    const plot = daily([
      ["2026-08-01", "0"],
      ["2026-08-02", "0"],
    ]);
    expect(plot?.areaAbove).toBeNull();
    expect(plot?.areaBelow).toBeNull();
  });

  it("marks each extreme at the point that produced it", () => {
    // The pair used to be a footer reading "low ... high ...", which asked a reader to match
    // two numbers to two places on a line by eye. The high here is the last point and the
    // low the first, so they sit at opposite ends and each label extends **away** from the
    // nearer edge -- otherwise the one at x=100% would hang outside the box.
    const plot = daily([
      ["2026-08-01", "10"],
      ["2026-08-02", "50"],
      ["2026-08-03", "90"],
    ]);
    expect(plot?.extremes?.low.left).toBe("0.000%");
    expect(plot?.extremes?.low.anchor).toBe("start");
    expect(plot?.extremes?.high.left).toBe("100.000%");
    expect(plot?.extremes?.high.anchor).toBe("end");
    // Centred on the point's own y, which is what makes it an annotation rather than a
    // caption: the padding puts it 8% clear of the frame, more than half a label.
    expect(plot?.extremes?.high.top).not.toBe(plot?.extremes?.low.top);
  });

  it("marks the first occurrence of an extreme, not the last", () => {
    const plot = daily([
      ["2026-08-01", "90"],
      ["2026-08-02", "10"],
      ["2026-08-03", "90"],
    ]);
    expect(plot?.extremes?.high.left).toBe("0.000%");
  });

  it("has no extreme marks on a flat series, where they would be one label drawn twice", () => {
    const plot = daily([
      ["2026-08-01", "500"],
      ["2026-08-02", "500"],
    ]);
    expect(plot?.extremes).toBeNull();
    // The value is not lost -- the y tick carries it.
    expect(plot?.yTicks).toEqual([{ value: "500", top: "50.000%" }]);
  });

  it("draws both fills and the zero line when the window crosses zero", () => {
    const plot = daily([
      ["2026-08-01", "-10"],
      ["2026-08-02", "10"],
    ]);
    expect(plot?.zeroY).toBe("25.00");
    expect(plot?.areaAbove?.startsWith("M0.00,25.00")).toBe(true);
    expect(plot?.areaAbove?.endsWith("Z")).toBe(true);
    // One shape, clipped twice by the component: splitting it here would mean interpolating
    // where the line crosses zero, and an interpolated crossing is a value nobody measured.
    expect(plot?.areaAbove).toBe(plot?.areaBelow);
  });

  it("reports the series extremes and never the ends of the domain", () => {
    // The defect, pinned. `low` and `high` are printed under the words "low" and "high", so
    // a padded end is a figure on screen that no measurement produced: this reported
    // `low 0.00 USD` for a month whose smallest unrealised P&L was 36,126.71.
    const plot = daily([
      ["2026-08-01", "36126.71"],
      ["2026-08-02", "44345.27"],
    ]);
    expect(plot?.low).toBe("36126.71");
    expect(plot?.high).toBe("44345.27");
    // And the padding still happened, which is what keeps the line off the frame.
    expect(plot?.path).not.toContain(",0.00");
    expect(plot?.path).not.toContain(",50.00");
  });

  it("reports one value twice for a flat series and draws it down the middle", () => {
    // A window that did not move is not a window whose low was zero. There is no span to
    // scale by, so the line sits in the middle and the y label beside it says which value.
    const plot = daily([
      ["2026-08-01", "500"],
      ["2026-08-02", "500"],
    ]);
    expect(plot?.low).toBe("500.00");
    expect(plot?.high).toBe("500.00");
    expect(plot?.path).toBe("M0.00,25.00L100.00,25.00");
  });

  it("spans the full width and inverts the y axis", () => {
    // First point at x=0, last at x=width; the larger value is nearer the top, which in SVG
    // is a *smaller* y. The 3.45 and 46.55 are the 8% padding, which is what keeps a line
    // that touches its own extremes off the frame of the box.
    const plot = daily([
      ["2026-08-01", "0"],
      ["2026-08-02", "100"],
    ]);
    expect(plot?.path).toBe("M0.00,46.55L100.00,3.45");
  });

  it("labels x with stamps out of the series, never interpolated ones", () => {
    const points: [string, string][] = [];
    for (let day = 1; day <= 9; day += 1) {
      points.push([`2026-08-0${day}`, String(day * 10)]);
    }
    const plot = daily(points);
    const stamps = points.map(([day]) => day);
    expect(plot?.xTicks.length).toBeGreaterThan(2);
    for (const tick of plot?.xTicks ?? []) {
      // An interpolated label is a date nothing was measured on, printed under a point that
      // was. Ticks are chosen from the series, so this holds by construction -- and this is
      // what fails if somebody replaces the choice with an even division of the span.
      expect(stamps, tick.label).toContain(tick.label);
    }
    expect(plot?.xTicks.at(0)?.left).toBe("0.000%");
    expect(plot?.xTicks.at(-1)?.left).toBe("100.000%");
  });

  it("keeps a real span from collapsing to two grid lines", () => {
    // Measured off the running board. This month asks for a step of 5,025 and misses 5,000
    // by half a percent; rounding the step *up* to the next candidate takes 10,000 and draws
    // two lines on a box 160 units tall. Rounding to the nearest takes 5,000 and draws four.
    const plot = daily([
      ["2026-07-25", "55539.39"],
      ["2026-08-24", "72869.61"],
    ]);
    expect(plot?.yTicks.map((tick) => tick.value)).toEqual([
      "55000",
      "60000",
      "65000",
      "70000",
    ]);
  });

  it("puts the y grid on round numbers inside the domain", () => {
    const plot = daily([
      ["2026-08-01", "100"],
      ["2026-08-02", "200"],
    ]);
    // A grid a reader can add up: 1, 2 or 5 times a power of ten, and every line inside the
    // padded domain rather than at its edges.
    expect(plot?.yTicks.map((tick) => tick.value)).toEqual(["100", "150", "200"]);
  });
});

describe("tooShortKey, plotInput and tickLabel", () => {
  const daily = pnl({ points: [] });
  const minute = pnl({ resolution: "minute" });

  it("counts a too-short session in minutes, not in days", () => {
    // The third of the resolution-split pair, and the one that had been missed: a session
    // with one stated minute rendered as "Only 1 day(s)", a unit nothing measured.
    expect(tooShortKey(minute)).not.toBe(tooShortKey(daily));
  });

  it("sends a daily answer to the daily entry point, carrying `day`", () => {
    const input = plotInput(
      pnl({ points: [{ day: "2026-08-01", at: null, market_value: "1", cost_basis: "1", unrealized: "7" }] })
    );
    expect(input.kind).toBe("daily");
    expect(input.points[0]).toEqual({ day: "2026-08-01", value: "7" });
  });

  it("passes a minute answer's missing `at` through as an empty stamp", () => {
    // Deliberately not `at ?? day`. An empty stamp fails the shape check, the series
    // degrades to index positions and loses its labels -- a visible consequence. Filling it
    // in from the day would draw a date as if it were an instant, silently.
    const input = plotInput(
      pnl({
        resolution: "minute",
        points: [{ day: "2026-08-01", at: null, market_value: "1", cost_basis: "1", unrealized: "7" }],
      })
    );
    expect(input.kind).toBe("minute");
    expect(input.points[0]).toEqual({ at: "", value: "7" });
  });

  it("drops the seconds from a minute label and keeps the date off it", () => {
    expect(tickLabel(minute, "2026-08-24T14:31:00+00:00")).toBe("14:31Z");
    expect(tickLabel(daily, "2026-08-24")).toBe("2026-08-24");
  });

  it("returns an unreadable stamp whole rather than slicing it into a lie", () => {
    expect(tickLabel(minute, "nonsense")).toBe("nonsense");
  });
});

describe("divergingWidth", () => {
  it("measures against the largest magnitude, so a loss and a gain of one size match", () => {
    expect(divergingWidth("-100", "100")).toBe("100.0%");
    expect(divergingWidth("50", "100")).toBe("50.0%");
  });

  it("is null rather than zero when there is no denominator", () => {
    // A zero-width bar reads as a contribution of nothing, which is a different claim.
    expect(divergingWidth("5", "0")).toBeNull();
  });

  it("throws on a malformed amount, like the rest of this module", () => {
    expect(() => divergingWidth("oops", "100")).toThrow();
  });

  it("clamps rather than overflowing its track", () => {
    expect(divergingWidth("200", "100")).toBe("100.0%");
  });
});

describe("largestMagnitude", () => {
  it("ignores the sign", () => {
    expect(largestMagnitude(["10", "-300", "20"])).toBe("300");
  });

  it("is null for an empty set", () => {
    expect(largestMagnitude([])).toBeNull();
  });
});
