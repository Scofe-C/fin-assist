import { cookies } from "next/headers";

/**
 * Which palette to render in, when the user has said.
 *
 * Deliberately tri-state, where `Locale` is not. There are three real answers --
 * light, dark, and *follow the system* -- and the third is the default the brief
 * asks for. Collapsing it into a boolean would mean choosing a mode on the user's
 * behalf on first load and then never being able to give the choice back.
 *
 * `null` means no choice has been made, and the caller must then render **no
 * `data-theme` attribute at all**. Not an empty one: `data-theme=""` still matches
 * `[data-theme]`, so `styles/tokens.css`'s `:root:not([data-theme])` stops
 * matching and the system branch dies silently -- a dark-preferring machine would
 * get the light palette with nothing in the markup looking wrong.
 *
 * A cookie rather than a URL parameter, and read on the server rather than from a
 * blocking inline script: the attribute is server-rendered, so there is no flash
 * of the wrong palette and no client JavaScript in the initial paint. That matters
 * here beyond taste -- the frontend image is already over budget, and the app has
 * to render correctly with no network.
 *
 * Separate from `lib/i18n.ts`'s pure half for the same reason `lib/locale.ts` is:
 * this module reads a request and cannot run in the test environment.
 */
/**
 * The form field the palette buttons submit under.
 *
 * Named here beside the cookie so the control and the server action cannot disagree
 * about it. A mismatch would not error -- `formData.get` would answer null, every press
 * would resolve to "follow the system", and the palette would appear to work in exactly
 * one of its three states.
 */
export const THEME_FIELD = "theme";

export const THEME_COOKIE = "theme";

export const THEMES = ["light", "dark"] as const;
export type Theme = (typeof THEMES)[number];

export function isTheme(value: string | undefined): value is Theme {
  return value !== undefined && (THEMES as readonly string[]).includes(value);
}

/** The persisted choice, or `null` to follow the system. */
export async function currentTheme(): Promise<Theme | null> {
  const store = await cookies();
  const fromCookie = store.get(THEME_COOKIE)?.value;
  if (isTheme(fromCookie)) return fromCookie;
  // `UI_THEME` lets a deployment start dark without anyone clicking, the same
  // affordance `UI_LOCALE` gives the language. An unset or unrecognised value
  // means follow the system, which is the brief's default rather than a fallback.
  const fromEnv = process.env.UI_THEME;
  return isTheme(fromEnv) ? fromEnv : null;
}
