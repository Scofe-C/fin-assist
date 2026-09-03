import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  CONTACT_OUTCOMES,
  SAVED_PARAM,
  UNREACHABLE,
  contactOutcomeKey,
  savedEmailFrom,
  wroteAddress,
} from "../lib/contact-view";
import { UNREACHABLE as PREFERENCE_UNREACHABLE, WRITE_OUTCOMES } from "../lib/settings-view";

/**
 * The address card's vocabulary, and the line between it and the five preferences.
 *
 * `outcome` arrives from the API as a bare `string` -- a Python tuple does not survive
 * into a JSON Schema -- so `CONTACT_OUTCOMES` is mirrored by hand in `lib/contact-view.ts`
 * and pinned here against **both** catalogues. A token with no phrase renders as itself,
 * which reads as deliberate rather than as a gap.
 *
 * The half worth guarding beyond that is the separation. An address is not a preference:
 * it has no tier, is never inferred, and reaches no prompt. Two vocabularies over one
 * `outcome` string is the shape this codebase has landed on four times now, and a token
 * read out of the wrong one words a sentence about a different action.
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

describe("the outcome vocabulary", () => {
  it("has a sentence in both catalogues for every outcome", () => {
    for (const { keys, locale } of MESSAGES) {
      for (const outcome of CONTACT_OUTCOMES) {
        expect(keys.has(contactOutcomeKey(outcome)), `${locale} ${outcome}`).toBe(true);
      }
      expect(keys.has(contactOutcomeKey(UNREACHABLE)), locale).toBe(true);
      expect(keys.has(contactOutcomeKey("something_new")), locale).toBe(true);
    }
  });

  it("gives each outcome its own sentence", () => {
    const keys = CONTACT_OUTCOMES.map(contactOutcomeKey);
    expect(new Set(keys).size).toBe(CONTACT_OUTCOMES.length);
  });

  it("tells an unrecognised outcome apart from no answer at all", () => {
    // One sends a reader to look at the backend, the other sends them to press the
    // button again. Collapsing them would give the same sentence to both.
    expect(contactOutcomeKey("something_new")).not.toBe(contactOutcomeKey(UNREACHABLE));
    expect(contactOutcomeKey(UNREACHABLE)).toBe("settings.contact.outcome.unreachable");
  });

  it("keeps `unreachable` out of the set the API can report", () => {
    expect(CONTACT_OUTCOMES as readonly string[]).not.toContain(UNREACHABLE);
  });

  it("says an unchanged address was not written", () => {
    // The same distinction `txn-form.wroteRow` draws for `already_written`. Saying
    // "saved" for a resubmitted form describes an event that did not happen.
    expect(wroteAddress("updated")).toBe(true);
    expect(wroteAddress("unchanged")).toBe(false);
    expect(wroteAddress("invalid_email")).toBe(false);
    expect(wroteAddress(UNREACHABLE)).toBe(false);
  });
});

describe("an address is not a preference", () => {
  it("does not share a message key with the preference outcomes", () => {
    // `updated` and `unchanged` are in both vocabularies and mean the same thing, so the
    // tokens collide on purpose. The sentences must not: one is about a preference card
    // and one is about where mail goes.
    const preferenceKeys = new Set(
      WRITE_OUTCOMES.map((outcome) => `settings.outcome.${outcome}`),
    );
    for (const outcome of CONTACT_OUTCOMES) {
      expect(preferenceKeys.has(contactOutcomeKey(outcome))).toBe(false);
    }
  });

  it("carries its own unreachable token rather than reusing the preferences' one", () => {
    // The two spell the same word and land in different query parameters. Sharing the
    // constant would invite sharing the parameter, and then one page's failed write
    // would render inside another's card.
    expect(UNREACHABLE).toBe(PREFERENCE_UNREACHABLE);
    expect(contactOutcomeKey(UNREACHABLE)).not.toBe("settings.outcome.unreachable");
  });

  it("has copy for the card itself in both catalogues", () => {
    for (const { keys, locale } of MESSAGES) {
      for (const key of [
        "settings.contact.title",
        "settings.contact.help",
        "settings.contact.field",
        "settings.contact.submit",
        "settings.contact.unreachable",
      ]) {
        expect(keys.has(key), `${locale} ${key}`).toBe(true);
      }
    }
  });
});

describe("reading the outcome back off the URL", () => {
  it("takes one parameter, because there is one address", () => {
    expect(savedEmailFrom({ [SAVED_PARAM]: "updated" })).toBe("updated");
  });

  it("answers null for absence, an empty value and an array", () => {
    expect(savedEmailFrom({})).toBeNull();
    expect(savedEmailFrom({ [SAVED_PARAM]: "" })).toBeNull();
    expect(savedEmailFrom({ [SAVED_PARAM]: ["updated", "unchanged"] })).toBeNull();
  });

  it("does not read the preference write's parameters", () => {
    // `?saved=risk_tolerance&outcome=updated` is a preference write landing on the same
    // page. It must not put a sentence in the address card.
    expect(savedEmailFrom({ saved: "risk_tolerance", outcome: "updated" })).toBeNull();
  });

  it("passes an unrecognised value through rather than filtering it", () => {
    // The token comes from the URL, so it is whatever a hand-edited address bar holds.
    // Filtering here would make a hand-edited value render nothing at all, where
    // `contactOutcomeKey` has a sentence saying the answer was not recognised.
    expect(savedEmailFrom({ [SAVED_PARAM]: "nonsense" })).toBe("nonsense");
    expect(contactOutcomeKey("nonsense")).toBe("settings.contact.outcome.unrecognised");
  });
});
