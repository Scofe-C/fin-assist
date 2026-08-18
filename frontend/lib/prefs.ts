/**
 * The two display preferences, as pure state machines.
 *
 * Here rather than in `lib/theme.ts` or a component because `vitest.config.ts` is
 * node-only: anything importing `next/headers` cannot be tested, and a cycle
 * that skips a state is exactly the bug a test catches and a glance does not.
 */

import { DEFAULT_LOCALE, type Locale } from "./i18n";
import type { Theme } from "./theme";

/** The value the "follow the system" control submits. Not a `Theme`. */
export const SYSTEM = "system";

/**
 * A submitted choice, as the cookie decision it stands for.
 *
 * This replaced a `nextTheme` cycle. The cycle existed because the control was a single
 * button, and its third stop was load-bearing for exactly that reason: "follow the
 * system" was reachable only if the button offered it. With three buttons every state is
 * one press away, there is no order to skip, and keeping the cycle function would have
 * left a tested function with no consumer -- which is the shape Unit 6b named.
 *
 * **`null` means delete the cookie, and that is the whole reason this is a function.**
 * Following the system is the *absence* of a choice, so it must not be stored as a
 * value: `"system"` in the cookie would mean `isTheme` had to know a third string and
 * `layout.tsx` had to map it back to no attribute -- two places to get wrong instead of
 * none. `data-theme=""` matches `[data-theme]` and would silently kill the
 * `prefers-color-scheme` branch.
 *
 * An unrecognised value also answers `null` rather than throwing. The input arrives from
 * a form, so it is attacker-controlled in principle and a stray one is a bad request,
 * not a crash -- and falling back to "follow the system" is the one outcome that asserts
 * nothing about what the reader wanted.
 */
export function themeChoice(submitted: string | null | undefined): Theme | null {
  if (submitted === "light" || submitted === "dark") return submitted;
  return null;
}

/** The other language. Two states, so there is nothing to cycle through. */
export function nextLocale(current: Locale): Locale {
  return current === "en" ? "zh" : DEFAULT_LOCALE;
}
