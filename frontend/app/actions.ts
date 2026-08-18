"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";

import { LOCALE_COOKIE } from "../lib/locale";
import { currentLocale } from "../lib/locale";
import { nextLocale, nextTheme } from "../lib/prefs";
import { THEME_COOKIE, currentTheme } from "../lib/theme";

/**
 * The only writers of the two preference cookies.
 *
 * Server actions rather than a client component with `document.cookie`, and the
 * reason is the same one that put the `data-theme` attribute on the server: the
 * toggles are plain `<form>` submissions, so they work with no client JavaScript
 * at all and the next paint is already correct. A client toggle would have to
 * either flash the old palette or ship a blocking inline script.
 *
 * Note `lib/locale.ts` has read `LOCALE_COOKIE` since Unit 7b-1 and nothing has
 * ever written it -- the language switch existed in the catalogues and was
 * unreachable from the interface. This is its first writer.
 */

const ONE_YEAR = 60 * 60 * 24 * 365;

/**
 * `revalidatePath("/", "layout")` rather than the current path.
 *
 * Both preferences are read in `app/layout.tsx`, so every route's output depends
 * on them; revalidating only the page the form happened to sit on would leave the
 * other routes rendering the previous choice until something else invalidated
 * them. The toggle is not a per-page setting and must not behave like one.
 */
function refresh(): void {
  revalidatePath("/", "layout");
}

export async function cycleTheme(): Promise<void> {
  const store = await cookies();
  const next = nextTheme(await currentTheme());
  if (next === null) {
    // Back to following the system, which is the *absence* of a choice and so the
    // absence of a cookie. Writing "system" as a value would mean `isTheme` had to
    // know a third string and `layout.tsx` had to map it back to no attribute --
    // two places to get wrong instead of none.
    store.delete(THEME_COOKIE);
  } else {
    store.set(THEME_COOKIE, next, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
  }
  refresh();
}

export async function toggleLocale(): Promise<void> {
  const store = await cookies();
  store.set(LOCALE_COOKIE, nextLocale(await currentLocale()), {
    path: "/",
    maxAge: ONE_YEAR,
    sameSite: "lax",
  });
  refresh();
}
