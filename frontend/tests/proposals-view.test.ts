import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  DECISION_OUTCOMES,
  addedItems,
  type Proposal,
  STRENGTHS,
  UNREACHABLE,
  decidedFrom,
  decidedIs,
  decisionOutcomeKey,
  isAddition,
  orphanOutcome,
  strengthKey,
  valueText,
} from "../lib/proposals-view";

/**
 * Every decision a proposal card makes, and the two closed sets that cannot be typed.
 *
 * `outcome` and `strength` arrive as bare `string` -- a Python `Final` tuple does not
 * survive into a JSON Schema -- so both are mirrored by hand and pinned here against
 * **both** catalogues. The same shape as `settings-view.test.ts` and
 * `reports-view.test.ts`, and the same failure prevented: a token with no phrase
 * renders as itself, which reads as deliberate rather than as a gap.
 *
 * The card is rendered on two pages, which is why these functions are not in
 * `settings-view.ts` -- and why this file exists at all: `vitest.config.ts` is
 * node-only, so a decision left in the shared component would be a decision with no
 * possible test on either page.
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

function proposal(over: Partial<Proposal> = {}): Proposal {
  return {
    id: 7,
    key: "exclusions",
    value: ["tobacco", "defense"],
    current_value: ["tobacco"],
    kind: "list",
    choices: [],
    strength: "stated",
    quote: "I do not want defense stocks",
    created_at: "2026-08-21T20:15:59.166930+00:00",
    seen_at: null,
    ...over,
  };
}

describe("the closed sets have copy in both catalogues", () => {
  it("every decision outcome has a sentence", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const outcome of DECISION_OUTCOMES) {
        expect(keys, `${outcome} in ${locale}`).toContain(decisionOutcomeKey(outcome));
      }
      // The two tokens that are not outcomes the API can report: one is a transport
      // failure and one is a backend this build does not know. Both reach a reader.
      expect(keys, locale).toContain(decisionOutcomeKey(UNREACHABLE));
      expect(keys, locale).toContain(decisionOutcomeKey("something-new"));
    }
  });

  it("every evidence strength has a question", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const strength of STRENGTHS) {
        expect(keys, `${strength} in ${locale}`).toContain(strengthKey(strength));
      }
      expect(keys, locale).toContain(strengthKey("certain"));
    }
  });

  it("the card's own copy exists in both", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const key of [
        "proposals.heading",
        "proposals.add",
        "proposals.set",
        "proposals.accept",
        "proposals.decline",
        // Section 3.3's third control, as a sentence. If this key ever disappears the
        // card silently becomes two buttons and no way to know that ignoring it is an
        // answer -- which is the whole reason it is not a button.
        "proposals.later",
      ]) {
        expect(keys, `${key} in ${locale}`).toContain(key);
      }
    }
  });
});

describe("an unrecognised token never borrows another one's sentence", () => {
  it("a new backend outcome is unrecognised rather than silent", () => {
    expect(decisionOutcomeKey("deferred")).toBe("proposals.outcome.unrecognised");
  });

  it("a transport failure is not an unrecognised outcome", () => {
    // Unit 30b's finding, one card over: "the API returned something we do not know"
    // sends a reader to look at the backend, and "the API did not answer" sends them
    // to press the button again. Only one of those happened.
    expect(decisionOutcomeKey(UNREACHABLE)).toBe("proposals.outcome.unreachable");
    expect(DECISION_OUTCOMES as readonly string[]).not.toContain(UNREACHABLE);
  });

  it("an unknown strength does not become a quote", () => {
    // `stated` claims the user said it. Reading an unknown third value as `stated`
    // would put quotation marks around something nobody promised was a quotation.
    expect(strengthKey("guessed")).toBe("proposals.ask.unknown");
  });
});

describe("what the card says would change", () => {
  it("a list-valued proposal reads as an addition", () => {
    expect(isAddition(proposal())).toBe(true);
    expect(valueText(proposal().value)).toBe("tobacco, defense");
  });

  it("a scalar proposal reads as a replacement", () => {
    const scalar = proposal({
      key: "risk_tolerance",
      value: "conservative",
      current_value: "moderate",
    });
    expect(isAddition(scalar)).toBe(false);
    expect(valueText(scalar.value)).toBe("conservative");
  });

  it("an addition names what it adds and not the list it would produce", () => {
    // Found by rendering `/settings`: the card said "add Defense, tobacco, coal to
    // your exclusions" with two of the three already stored. Every value on the wire
    // was right; the sentence was not.
    expect(addedItems(proposal({ value: ["Defense", "tobacco", "coal"], current_value: ["Defense", "tobacco"] }))).toEqual(["coal"]);
  });

  it("an entry already stored under another spelling is not new", () => {
    // `normalise` deduplicates case-insensitively and keeps the first spelling, so a
    // merged list can hold `Defense` where the marker said `defense`.
    expect(addedItems(proposal({ value: ["Defense"], current_value: ["defense"] }))).toEqual([]);
  });

  it("a first exclusion is still an addition", () => {
    // `current_value` is an empty list rather than null when the key exists and holds
    // nothing, so the sentence stays "add X" rather than flipping to "set X" for the
    // first entry only.
    expect(isAddition(proposal({ value: ["defense"], current_value: [] }))).toBe(true);
  });

  it("a null value renders as nothing rather than as the word null", () => {
    expect(valueText(null)).toBe("");
  });
});

describe("the answer to a decision whose card has gone", () => {
  const decided = { id: "7", outcome: "declined", key: "exclusions" };
  const KEYS = ["risk_tolerance", "horizon", "exclusions", "goals", "report_focus"];

  it("is reported when the card it names is no longer rendered", () => {
    // Every successful answer removes its own card, so this is the ordinary case and
    // not the edge one. Declining otherwise changes nothing a reader can see at all.
    expect(orphanOutcome(decided, [], KEYS)).toBe("declined");
    expect(orphanOutcome(decided, [proposal({ id: 8 })], KEYS)).toBe("declined");
  });

  it("is not reported twice when the card is still there", () => {
    // `stale` and `already_decided` happen while the card stands, and the card carries
    // its own sentence -- two renderings of one outcome would read as two events.
    expect(orphanOutcome(decided, [proposal({ id: 7 })], KEYS)).toBeNull();
  });

  it("says nothing when no decision was made", () => {
    expect(orphanOutcome(null, [], KEYS)).toBeNull();
  });

  it("never confirms a write on a preference the page is not showing", () => {
    // The outcome travels in the query string, so this is a link somebody can send.
    // Before the key travelled, `?decided=999999&outcome=accepted` rendered "Saved."
    // for something that never happened.
    const invented = { id: "999999", outcome: "accepted", key: "holdings" };
    expect(orphanOutcome(invented, [], KEYS)).toBeNull();
    expect(orphanOutcome({ ...invented, key: null }, [], KEYS)).toBeNull();
  });

  it("lets the one outcome that names nothing through", () => {
    // `not_found` has no row and therefore no key, and its sentence -- this has already
    // been answered somewhere else -- is true of a made-up id as well as a real one.
    expect(orphanOutcome({ id: "9", outcome: "not_found", key: null }, [], KEYS)).toBe(
      "not_found",
    );
  });
});

describe("the outcome in the URL", () => {
  it("needs both halves", () => {
    expect(decidedFrom({ decided: "7" })).toBeNull();
    expect(decidedFrom({ outcome: "accepted" })).toBeNull();
    expect(decidedFrom({})).toBeNull();
  });

  it("reads an id, an outcome and the key it was about", () => {
    expect(decidedFrom({ decided: "7", outcome: "accepted", key: "goals" })).toEqual({
      id: "7",
      outcome: "accepted",
      key: "goals",
    });
    // `not_found` carries no key, and that absence is a value rather than a gap.
    expect(decidedFrom({ decided: "7", outcome: "not_found" })?.key).toBeNull();
  });

  it("refuses anything that is not digits", () => {
    // The id is opaque and never parsed, so the check is the only thing between a
    // hand-edited address bar and a card claiming an outcome that was never posted.
    expect(decidedFrom({ decided: "7 ", outcome: "accepted" })).toBeNull();
    expect(decidedFrom({ decided: "../7", outcome: "accepted" })).toBeNull();
  });

  it("matches only the card it names", () => {
    const decided = decidedFrom({ decided: "7", outcome: "accepted" });
    expect(decidedIs(decided, 7)).toBe(true);
    expect(decidedIs(decided, 8)).toBe(false);
    expect(decidedIs(null, 7)).toBe(false);
  });
});
