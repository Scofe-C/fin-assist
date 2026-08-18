/**
 * The two display preferences.
 *
 * `lib/prefs.ts` exists in order to be testable -- anything reading a cookie imports
 * `next/headers`, and `vitest.config.ts` is node-only, so a decision written inside the
 * server action is a decision no test can reach.
 *
 * ## What this file used to assert, and why it changed
 *
 * It tested a `nextTheme` cycle over **four** calls, because three would have shown
 * `null -> light -> dark` and stopped, and the state that would silently disappear was
 * the return to `null` -- "follow the system", which is the default and the one state a
 * reader could not get back to if the cycle dropped it.
 *
 * The cycle is gone: the control is three icon buttons now, so every state is one press
 * away and there is no order to skip. **The claim that mattered survives**, because it
 * was never really about the cycle -- it was about `null` meaning *delete the cookie*
 * rather than storing a third value. `themeChoice` is where that decision lives now and
 * it is asserted below in both directions.
 */

import { describe, expect, it } from "vitest";

import { SYSTEM, nextLocale, themeChoice } from "../lib/prefs";

describe("themeChoice", () => {
  it("passes through the two real palettes", () => {
    expect(themeChoice("light")).toBe("light");
    expect(themeChoice("dark")).toBe("dark");
  });

  it("answers null for follow-the-system, which means delete the cookie", () => {
    // The assertion this file exists for. Following the system is the *absence* of a
    // choice, so storing "system" as a value would mean `isTheme` had to know a third
    // string and `layout.tsx` had to map it back to no attribute -- and `data-theme=""`
    // matches `[data-theme]`, which silently kills the prefers-color-scheme branch. A
    // dark-preferring machine would get the light palette with nothing looking wrong.
    expect(themeChoice(SYSTEM)).toBeNull();
    expect(SYSTEM).not.toBe("light");
    expect(SYSTEM).not.toBe("dark");
  });

  it("treats an unrecognised value as follow-the-system rather than throwing", () => {
    // The input arrives from a form, so a stray value is a bad request and not a crash.
    // Falling back to "follow the system" is the one outcome that asserts nothing about
    // what the reader wanted; defaulting to `light` would impose a palette on a
    // dark-preferring machine on the strength of a typo.
    for (const junk of ["", "SYSTEM", "Light", "auto", "true", "null"]) {
      expect(themeChoice(junk)).toBeNull();
    }
    expect(themeChoice(null)).toBeNull();
    expect(themeChoice(undefined)).toBeNull();
  });

  it("is case-sensitive on the values it accepts", () => {
    // The boring half, and the half that would break silently: if this folded case, the
    // set of accepted strings would be larger than the set the buttons submit, and the
    // control would appear to work while accepting input nothing produces.
    expect(themeChoice("LIGHT")).toBeNull();
    expect(themeChoice("Dark")).toBeNull();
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
