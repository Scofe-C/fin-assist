import { cookies } from "next/headers";

import { DEFAULT_LOCALE, type Locale, isLocale } from "./i18n";

/**
 * Which language to render in.
 *
 * A cookie rather than a URL segment: there is one user, the choice is sticky, and
 * a `[locale]` segment would double every route for a preference that changes about
 * never. `UI_LOCALE` sets the default so a deployment can start in Chinese without
 * anyone clicking anything.
 *
 * Separate from `lib/i18n.ts` because that module is pure and runs in the test
 * environment; this one reads a request and only works on the server.
 */
export const LOCALE_COOKIE = "locale";

export async function currentLocale(): Promise<Locale> {
  const store = await cookies();
  const fromCookie = store.get(LOCALE_COOKIE)?.value;
  if (isLocale(fromCookie)) return fromCookie;
  const fromEnv = process.env.UI_LOCALE;
  return isLocale(fromEnv) ? fromEnv : DEFAULT_LOCALE;
}
