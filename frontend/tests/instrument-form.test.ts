import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  CREATE_OUTCOMES,
  UNREACHABLE,
  VENUE_PARAM,
  assetClassKey,
  backfillKey,
  createdRow,
  isChoice,
  outcomeKey,
  parseVenue,
  pendingFeedKey,
  venueHref,
} from "../lib/instrument-form";
import type { Venue } from "../lib/instrument-form";

/**
 * Every decision the "add an instrument" form makes, and the closed set that cannot be
 * typed.
 *
 * `outcome` arrives from the API as a bare `string`, so `CREATE_OUTCOMES` is mirrored by
 * hand and pinned here against **both** catalogues -- `txn-form.test.ts`,
 * `settings-view.test.ts` and `reports-view.test.ts` all do the same thing for the same
 * reason: a token with no phrase renders as itself, which reads as deliberate rather than
 * as a gap.
 *
 * The venues are **not** mirrored and there is nothing here asserting a list of them.
 * That is the point of the split: a venue is an offer, it comes from the wire, and a test
 * pinning `["ARCX", "CRYPTO", "XNAS", "XNYS"]` would be a second place to update when
 * this build gains a provider -- and the one that gets forgotten.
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

const XNAS: Venue = {
  exchange: "XNAS",
  asset_classes: ["equity", "etf"],
  currencies: ["USD"],
  stream_src: "finnhub_ws",
  bar_src: "alpaca",
};

const CRYPTO: Venue = {
  exchange: "CRYPTO",
  asset_classes: ["crypto"],
  currencies: ["USD", "EUR"],
  stream_src: "binance",
  bar_src: "binance_rest",
};

const OFFERED = [XNAS, CRYPTO];

describe("the outcome vocabulary", () => {
  it("has a sentence in both catalogues for every outcome", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const outcome of CREATE_OUTCOMES) {
        expect(keys, `${outcome} in ${locale}`).toContain(outcomeKey(outcome));
      }
    }
  });

  it("has a sentence for an API that did not answer at all", () => {
    for (const { locale, keys } of MESSAGES) {
      expect(keys, locale).toContain(outcomeKey(UNREACHABLE));
    }
  });

  it("falls back rather than rendering a token a reader would see raw", () => {
    expect(outcomeKey("something_new")).toBe(outcomeKey(UNREACHABLE));
  });

  it("counts only a create as having made a row", () => {
    expect(createdRow("created")).toBe(true);
    // The instrument the reader asked for is there either way, so "did it work" is the
    // wrong question. What differs is whether this press scheduled a history.
    expect(createdRow("already_exists")).toBe(false);
    expect(createdRow("feed_quota_exhausted")).toBe(false);
    expect(createdRow(UNREACHABLE)).toBe(false);
  });
});

describe("the asset class labels", () => {
  it("has a label in both catalogues for every class the schema allows", () => {
    // `instrument.asset_class`'s CHECK, written out rather than read off a venue: the
    // point is that every class a venue *could* offer has copy, and a test reading its
    // expectation from the same place the code does would agree with any answer.
    for (const { locale, keys } of MESSAGES) {
      for (const assetClass of ["equity", "etf", "crypto"]) {
        expect(keys, `${assetClass} in ${locale}`).toContain(assetClassKey(assetClass));
      }
    }
  });
});

describe("what to say after a create", () => {
  it("says a history was scheduled", () => {
    const key = backfillKey("created", true);
    expect(key).not.toBeNull();
    for (const { locale, keys } of MESSAGES) expect(keys, locale).toContain(key as string);
  });

  it("says a history was not scheduled, which is a different sentence", () => {
    // Reachable: `enqueue` is ON CONFLICT DO NOTHING on (kind, idempotency_key), so a
    // job already queued for this instrument collapses the second one. That reads like
    // "already exists" and is not it -- a row *was* created here.
    const key = backfillKey("created", false);
    expect(key).not.toBeNull();
    expect(key).not.toBe(backfillKey("created", true));
    for (const { locale, keys } of MESSAGES) expect(keys, locale).toContain(key as string);
  });

  it("says nothing about history when nothing was created", () => {
    // An `already_exists` schedules nothing on purpose, and printing "no history was
    // scheduled" there would read as a fault rather than as the correct outcome.
    expect(backfillKey("already_exists", false)).toBeNull();
    expect(backfillKey("unknown_venue", true)).toBeNull();
  });

  it("warns that a live feed is waiting on a streamer restart", () => {
    const key = pendingFeedKey("created", true);
    expect(key).not.toBeNull();
    for (const { locale, keys } of MESSAGES) expect(keys, locale).toContain(key as string);
  });

  it("says nothing about a feed for a bars-only instrument", () => {
    // There is no feed to wait for, and a caveat about one would describe a state the
    // instrument is not in.
    expect(pendingFeedKey("created", false)).toBeNull();
  });

  it("says nothing about a feed when nothing was created", () => {
    expect(pendingFeedKey("already_exists", true)).toBeNull();
  });
});

describe("which venue the form is filled for", () => {
  it("takes the venue from the URL when it was offered", () => {
    expect(parseVenue({ [VENUE_PARAM]: "CRYPTO" }, OFFERED)).toBe(CRYPTO);
  });

  it("takes the first offered venue rather than a literal", () => {
    // So this module has no opinion about what XNAS is. The offer comes from
    // `domain/venues.VENUES` over the wire.
    expect(parseVenue({}, OFFERED)).toBe(XNAS);
    expect(parseVenue({}, [CRYPTO, XNAS])).toBe(CRYPTO);
  });

  it("refuses a venue the backend did not offer", () => {
    // The important direction. A URL naming XSHG must not draw a form for it: this build
    // has no provider for that market, so the instrument would be priced by nothing.
    expect(parseVenue({ [VENUE_PARAM]: "XSHG" }, OFFERED)).toBe(XNAS);
  });

  it("answers null when nothing is offered", () => {
    expect(parseVenue({ [VENUE_PARAM]: "XNAS" }, [])).toBeNull();
  });

  it("keeps the form open and carries the scope when a venue changes", () => {
    expect(venueHref("/holdings", 2, "CRYPTO")).toBe(
      `/holdings?account=2&add=instrument&${VENUE_PARAM}=CRYPTO`,
    );
    expect(venueHref("/holdings", null, "XNAS")).toBe(
      `/holdings?add=instrument&${VENUE_PARAM}=XNAS`,
    );
  });
});

describe("whether a vocabulary is a control", () => {
  it("treats two or more options as a choice", () => {
    expect(isChoice(CRYPTO.currencies)).toBe(true);
    expect(isChoice(XNAS.asset_classes)).toBe(true);
  });

  it("treats one option as a fact", () => {
    // A `<select>` with one option is a control whose every activation does nothing --
    // the rule this repo applied to a table row that linked nowhere and to `1H`.
    expect(isChoice(XNAS.currencies)).toBe(false);
    expect(isChoice(CRYPTO.asset_classes)).toBe(false);
  });

  it("treats none as a fact rather than crashing", () => {
    // Unreachable through the API -- `test_venues.py` asserts every venue offers at
    // least one of each -- and it renders an empty hidden field rather than an empty
    // control if it ever happens.
    expect(isChoice([])).toBe(false);
  });
});
