/**
 * The two display preferences, as pure state machines.
 *
 * Here rather than in `lib/theme.ts` or a component because `vitest.config.ts` is
 * node-only: anything importing `next/headers` cannot be tested, and a cycle
 * that skips a state is exactly the bug a test catches and a glance does not.
 */

import { DEFAULT_LOCALE, type Locale } from "./i18n";
import type { Theme } from "./theme";

/**
 * The next palette in the cycle, including back to "follow the system".
 *
 * Three stops rather than two, and the third is the point: "follow the system" is
 * reachable only if the control offers it, and a two-way switch would let a user
 * leave that state on the first click and never get back to it.
 */
export function nextTheme(current: Theme | null): Theme | null {
  if (current === null) return "light";
  return current === "light" ? "dark" : null;
}

/** The other language. Two states, so there is nothing to cycle through. */
export function nextLocale(current: Locale): Locale {
  return current === "en" ? "zh" : DEFAULT_LOCALE;
}
