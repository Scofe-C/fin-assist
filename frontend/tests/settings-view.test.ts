import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  ATTRIBUTABLE,
  type Preference,
  TIERS,
  UNREACHABLE,
  WRITE_OUTCOMES,
  asChoice,
  asList,
  asText,
  choiceKey,
  helpKey,
  isTier,
  labelKey,
  outcomeKey,
  savedFrom,
  tierKey,
} from "../lib/settings-view";

/**
 * Every decision `/settings` makes, and the two closed sets that cannot be typed.
 *
 * `tier` and `outcome` arrive from the API as bare `string` -- a Python `Final`
 * tuple does not survive into a JSON Schema -- so both are mirrored by hand in
 * `lib/settings-view.ts` and pinned here against **both** catalogues. Same shape as
 * `reports-view.test.ts`, and the same failure it prevents: a token with no phrase
 * renders as itself, which reads as deliberate rather than as a gap.
 *
 * On this page that failure is worse than elsewhere. A missing tier sentence is a
 * value displayed with no statement about where it came from, on the one surface
 * whose entire purpose is making that statement.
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

// The five keys and the three vocabularies, mirrored from `domain/preferences.py`
// once more -- this file is the one place that asserts every label exists, so it
// needs the whole cross product.
const KEYS = ["risk_tolerance", "horizon", "exclusions", "goals", "report_focus"];
const CHOICES: Record<string, string[]> = {
  risk_tolerance: ["conservative", "moderate", "aggressive"],
  horizon: ["short_term", "medium_term", "long_term"],
  report_focus: ["risk", "performance", "allocation"],
};

function pref(over: Partial<Preference> = {}): Preference {
  return {
    key: "risk_tolerance",
    value: "moderate",
    kind: "choice",
    choices: CHOICES.risk_tolerance,
    tier: "default_unseen",
    attributable: false,
    source: "default",
    seen_at: null,
    evidence_quote: null,
    ...over,
  } as Preference;
}

describe("the closed sets have copy in both languages", () => {
  for (const { locale, keys } of MESSAGES) {
    it(`every tier has a sentence in ${locale}`, () => {
      for (const tier of TIERS) expect(keys).toContain(tierKey(tier));
      // And the fallback, which is the one a backend growing a sixth tier reaches.
      expect(keys).toContain(tierKey("something_new"));
    });

    it(`every write outcome has a sentence in ${locale}`, () => {
      for (const outcome of WRITE_OUTCOMES) expect(keys).toContain(outcomeKey(outcome));
      expect(keys).toContain(outcomeKey(UNREACHABLE));
      expect(keys).toContain(outcomeKey("something_new"));
    });

    it(`every preference key has a label and a help line in ${locale}`, () => {
      for (const key of KEYS) {
        expect(keys).toContain(labelKey(key));
        expect(keys).toContain(helpKey(key));
      }
    });

    it(`every member of every vocabulary has a label in ${locale}`, () => {
      for (const [key, values] of Object.entries(CHOICES)) {
        for (const value of values) expect(keys).toContain(choiceKey(key, value));
      }
    });
  }
});

describe("tiers", () => {
  it("recognises exactly the five", () => {
    expect(TIERS).toHaveLength(5);
    for (const tier of TIERS) expect(isTier(tier)).toBe(true);
    // `proposed` is not a sixth tier. It is an exclusion in the store's WHERE
    // clause, so a preference in that state never reaches this page at all -- and
    // if one ever did, it would be described as unrecognised rather than as
    // something the user believes.
    expect(isTier("proposed")).toBe(false);
    expect(tierKey("proposed")).toBe("settings.tier.unknown");
  });

  it("keeps the three attributable ones apart from the two that are not", () => {
    expect([...ATTRIBUTABLE].sort()).toEqual(
      ["chat_inferred", "chat_stated", "form_active"].sort(),
    );
    // The line most likely to be argued with, asserted rather than described:
    // seeing a default and changing nothing is silence, and silence is not assent.
    expect(ATTRIBUTABLE).not.toContain("default_seen");
    expect(ATTRIBUTABLE).not.toContain("default_unseen");
  });
});

describe("a value's shape", () => {
  it("reads a list only when there is one", () => {
    expect(asList(pref({ key: "exclusions", kind: "list", value: ["defense"] }))).toEqual([
      "defense",
    ]);
    // The branch that matters: a nine-character `goals` string is not nine tags.
    expect(asList(pref({ key: "goals", kind: "text", value: "retire at" }))).toEqual([]);
    expect(asList(pref({ value: null }))).toEqual([]);
  });

  it("reads empty text as absent, because the two render differently", () => {
    expect(asText(pref({ kind: "text", value: "retire at 60" }))).toBe("retire at 60");
    expect(asText(pref({ kind: "text", value: "" }))).toBeNull();
    expect(asText(pref({ kind: "text", value: null }))).toBeNull();
    expect(asText(pref({ kind: "list", value: ["defense"] }))).toBeNull();
  });

  it("selects nothing when the stored value is outside its own vocabulary", () => {
    expect(asChoice(pref())).toBe("moderate");
    // Only reachable if a vocabulary shrank while rows still held the removed
    // member. Highlighting a neighbour would assert a choice nobody made.
    expect(asChoice(pref({ value: "reckless" }))).toBeNull();
    expect(asChoice(pref({ value: null }))).toBeNull();
  });
});

describe("the outcome in the URL", () => {
  it("needs both halves", () => {
    expect(savedFrom({ saved: "goals", outcome: "updated" })).toEqual({
      key: "goals",
      outcome: "updated",
    });
    // An absence must not carry a value: `?saved=` alone would have to mean "it
    // worked", which is the sentinel hazard this project has paid for twice.
    expect(savedFrom({ saved: "goals" })).toBeNull();
    expect(savedFrom({ outcome: "updated" })).toBeNull();
    expect(savedFrom({})).toBeNull();
  });

  it("ignores a repeated parameter rather than picking one", () => {
    expect(savedFrom({ saved: ["goals", "horizon"], outcome: "updated" })).toBeNull();
  });

  it("tells a transport failure from an outcome the API reported", () => {
    // The one place this deliberately differs from `ackOutcomeKey`. "The API
    // returned something unrecognised" sends a reader to the backend; "the API did
    // not answer" sends them to press the button again.
    expect(outcomeKey(UNREACHABLE)).toBe("settings.outcome.unreachable");
    expect(outcomeKey("teleported")).toBe("settings.outcome.unrecognised");
    expect(outcomeKey("unchanged")).toBe("settings.outcome.unchanged");
  });
});
