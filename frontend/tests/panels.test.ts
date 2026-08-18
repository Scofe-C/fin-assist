/**
 * Which rails are put away, and the asymmetry that makes it a state machine worth testing.
 *
 * `lib/panels.ts` exists to be testable: the server action imports `next/headers` and
 * `vitest.config.ts` is node-only, so a branch written there is a branch no test reaches.
 *
 * The case these exist for is that **collapsed is stored and expanded is not**. The
 * absence of a cookie has to mean expanded, and getting that backwards gives a product
 * where every rail is hidden on a first visit -- which looks like a broken build rather
 * than a preference.
 */

import { describe, expect, it } from "vitest";

import {
  COLLAPSED,
  PANELS,
  isCollapsed,
  isPanel,
  panelCookie,
  toggled,
} from "../lib/panels";

describe("isCollapsed", () => {
  it("treats an absent cookie as expanded", () => {
    // A reader who has never touched the control has expressed no preference, and expanded
    // is the default. If this returned true, a fresh visit would show neither rail.
    expect(isCollapsed(undefined)).toBe(false);
  });

  it("only the one exact value collapses", () => {
    expect(isCollapsed(COLLAPSED)).toBe(true);
    // Anything else is expanded, including strings that look like they should work. A
    // cookie this module did not write is not a preference this module can honour.
    for (const junk of ["", "true", "1", "hidden", "Collapsed", "expanded"]) {
      expect(isCollapsed(junk), `${junk} should not collapse`).toBe(false);
    }
  });
});

describe("toggled", () => {
  it("expanding deletes the cookie rather than writing a second value", () => {
    // `null` means delete. Writing "expanded" would need a reader everywhere the cookie is
    // consulted, and would make the default impossible to change later without every
    // stored cookie becoming a lie about what the reader chose. Same discipline as
    // `themeChoice` returning null for follow-the-system.
    expect(toggled(COLLAPSED)).toBeNull();
  });

  it("collapsing writes the one value", () => {
    expect(toggled(undefined)).toBe(COLLAPSED);
  });

  it("round-trips in two presses and not one", () => {
    // Walked rather than spot-checked. A toggle that got stuck in either state would pass
    // one of the two assertions above on its own.
    const first = toggled(undefined);
    expect(first).toBe(COLLAPSED);
    const second = toggled(first ?? undefined);
    expect(second).toBeNull();
    expect(toggled(second ?? undefined)).toBe(COLLAPSED);
  });
});

describe("panelCookie", () => {
  it("gives the two rails different cookies, so they collapse independently", () => {
    // Section 7's word is "independently". One shared cookie would put them in lockstep,
    // which is the failure a single boolean invites.
    const names = PANELS.map(panelCookie);
    expect(new Set(names).size).toBe(PANELS.length);
  });

  it("prefixes, so neither collides with the other two preferences", () => {
    // `theme` and `locale` are cookies on the same path. An unprefixed `chat` cookie is one
    // rename away from a collision, and the symptom would be a palette that changes when
    // you hide a rail.
    for (const panel of PANELS) {
      expect(panelCookie(panel)).toBe(`panel-${panel}`);
      expect(panelCookie(panel)).not.toBe("theme");
      expect(panelCookie(panel)).not.toBe("locale");
    }
  });
});

describe("isPanel", () => {
  it("accepts the two real panels", () => {
    for (const panel of PANELS) expect(isPanel(panel)).toBe(true);
  });

  it("rejects anything else, because the value arrives from a form", () => {
    // The action ignores an unknown panel rather than raising: a stray value is a bad
    // request, and changing nothing cannot corrupt a preference the reader did express.
    for (const junk of ["", "Rail", "sidebar", "both", null, undefined, 1, {}]) {
      expect(isPanel(junk)).toBe(false);
    }
  });
});
