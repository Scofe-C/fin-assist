import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  REVERSED_PARAM,
  REVERSE_OUTCOMES,
  UNREACHABLE,
  outcomeKey,
  parseOutcome,
  wroteCorrection,
} from "../lib/reverse-form";
import { WRITE_OUTCOMES } from "../lib/txn-form";

const catalogue = (locale: string): Record<string, string> =>
  JSON.parse(fs.readFileSync(path.join(__dirname, "..", "messages", `${locale}.json`), "utf8"));

describe("REVERSE_OUTCOMES", () => {
  it("is the seven `services/ledger.REVERSE_OUTCOMES` reports", () => {
    // Mirrored by hand because `openapi.json` types `outcome` as a bare `string` -- it comes
    // from a `TypedDict` whose field is `str`, and a Python tuple does not survive into JSON
    // Schema. So the count is asserted, or a member dropped in a refactor is invisible here.
    expect(REVERSE_OUTCOMES.length).toBe(7);
    expect(new Set(REVERSE_OUTCOMES).size).toBe(7);
  });

  it("is a different set from the entry form's, sharing only the two successes", () => {
    // The reason they must not be merged: `unsupported_kind` refuses a kind somebody chose
    // from a list of four, `unsupported_target_kind` refuses the kind of a row already in the
    // ledger and not choosable at all. One sentence cannot say both.
    const shared = REVERSE_OUTCOMES.filter((outcome) =>
      (WRITE_OUTCOMES as readonly string[]).includes(outcome),
    );
    expect(shared).toEqual(["written", "already_written"]);
    // And `future_trade_date` cannot occur on this path at all -- the date is not submitted.
    expect(REVERSE_OUTCOMES).not.toContain("future_trade_date");
  });
});

describe("outcomeKey", () => {
  it("gives each outcome its own key", () => {
    const keys = REVERSE_OUTCOMES.map(outcomeKey);
    expect(new Set(keys).size).toBe(REVERSE_OUTCOMES.length);
  });

  it("falls back rather than rendering an unrecognised token on the page", () => {
    // A backend outcome this build has no copy for then reads as "something happened that
    // this page does not understand", which is true, instead of as an English word in the
    // middle of a Chinese page.
    expect(outcomeKey("invented_last_week")).toBe(`reverse.outcome.${UNREACHABLE}`);
    expect(outcomeKey("")).toBe(`reverse.outcome.${UNREACHABLE}`);
  });

  it("keeps the transport failure out of the outcome set", () => {
    // The API refusing is an answer; the API not answering is not, and only one of the two
    // tells a reader whether the ledger changed. Same split `txn-form` and `settings-view`
    // both make.
    expect(REVERSE_OUTCOMES).not.toContain(UNREACHABLE);
  });
});

describe("wroteCorrection", () => {
  it("is true for `written` and nothing else", () => {
    // `already_written` answers false: the ledger holds the correction, and nothing was
    // appended by the press that produced this answer. A page claiming otherwise would be
    // reporting a write that did not happen.
    for (const outcome of REVERSE_OUTCOMES) {
      expect(wroteCorrection(outcome), outcome).toBe(outcome === "written");
    }
    expect(wroteCorrection(UNREACHABLE)).toBe(false);
  });
});

describe("parseOutcome", () => {
  it("reads the parameter the action redirects with", () => {
    expect(parseOutcome({ [REVERSED_PARAM]: "written" })).toBe("written");
  });

  it("is null when there has not been a correction", () => {
    // Absent and empty are the same claim here -- nothing happened -- and both must not
    // render a sentence. A `""` reaching `outcomeKey` would print the unreachable copy on a
    // page nobody had pressed anything on.
    expect(parseOutcome({})).toBeNull();
    expect(parseOutcome({ [REVERSED_PARAM]: "" })).toBeNull();
  });

  it("takes the first value when the parameter is repeated, and keeps an unknown one", () => {
    // Returned rather than discarded, because `outcomeKey` already has a sentence for an
    // unknown token and a hand-edited URL is not worth a blank page.
    expect(parseOutcome({ [REVERSED_PARAM]: ["written", "already_reversed"] })).toBe("written");
    expect(parseOutcome({ [REVERSED_PARAM]: "nonsense" })).toBe("nonsense");
  });
});

describe("the catalogues", () => {
  it("has copy for every outcome and the unreachable sentence, in both locales", () => {
    // `outcomeKey` falls back rather than rendering a key, so a missing message is invisible
    // in the browser -- which makes this the only place it can fail loudly.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      for (const outcome of [...REVERSE_OUTCOMES, UNREACHABLE, "something_new"]) {
        expect(messages[outcomeKey(outcome)], `${locale} ${outcome}`).toBeTruthy();
      }
      for (const key of ["txn.reverse.action", "txn.reverse.title"]) {
        expect(messages[key], `${locale} ${key}`).toBeTruthy();
      }
    }
  });

  it("says the ledger keeps both rows, in both locales", () => {
    // The one claim this whole feature rests on for a reader: nothing is edited and nothing
    // is deleted. A locale that lost it would leave somebody believing a row disappeared.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      expect(messages["txn.append_only"], locale).toBeTruthy();
      expect(messages["reverse.outcome.written"], locale).toBeTruthy();
    }
  });
});
