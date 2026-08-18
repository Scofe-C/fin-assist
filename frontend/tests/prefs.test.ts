/**
 * The two preference cycles.
 *
 * `lib/prefs.ts` exists in order to be testable -- its own docstring says a cycle that
 * skips a state is the bug a test catches and a glance does not -- and it shipped
 * without one, which is the same shape as the defect this unit found in the holdings
 * table: the argument for pulling logic somewhere testable, followed by not testing it.
 *
 * The theme cycle is asserted over **four** calls rather than three. Three would show
 * `null -> light -> dark` and stop, and the state that would silently disappear is the
 * return to `null` -- "follow the system", which is the default and the only one a user
 * cannot get back to if the cycle drops it.
 */

import { describe, expect, it } from "vitest";

import { nextLocale, nextTheme } from "../lib/prefs";

describe("nextTheme", () => {
  it("returns to follow-the-system after dark", () => {
    // The fourth call is the assertion that matters. A two-stop cycle would pass every
    // step below except this one.
    expect(nextTheme(null)).toBe("light");
    expect(nextTheme("light")).toBe("dark");
    expect(nextTheme("dark")).toBeNull();
  });

  it("visits all three states and comes back, in order", () => {
    // Walked rather than spot-checked, so a cycle that happened to be a permutation of
    // the right values in the wrong order could not pass.
    const seen: (string | null)[] = [];
    let current: "light" | "dark" | null = null;
    for (let i = 0; i < 4; i += 1) {
      current = nextTheme(current);
      seen.push(current);
    }
    expect(seen).toEqual(["light", "dark", null, "light"]);
  });
});

describe("nextLocale", () => {
  it("round-trips between the two languages", () => {
    expect(nextLocale("en")).toBe("zh");
    expect(nextLocale("zh")).toBe("en");
    // Two states, so the round trip is the whole contract: a toggle that could not get
    // back would strand a reader in a language they may not read.
    expect(nextLocale(nextLocale("en"))).toBe("en");
  });
});
