"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";

import { LOCALE_COOKIE } from "../lib/locale";
import { currentLocale } from "../lib/locale";
import {
  PANEL_FIELD,
  isPanel,
  panelCookie,
  toggled,
} from "../lib/panels";
import { nextLocale, themeChoice } from "../lib/prefs";
import { THEME_COOKIE, THEME_FIELD } from "../lib/theme";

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

/**
 * Set the palette from a submitted choice, or clear it to follow the system.
 *
 * Takes `FormData` because a submit button's `name`/`value` lands there, which is what
 * keeps three explicit buttons working with **no client JavaScript** -- the same
 * property the cycling version had and the reason neither is a client component. It
 * replaced `cycleTheme`: with a button per state there is no cycle to advance.
 *
 * The decision is `themeChoice`, in `lib/prefs.ts`, so that it is testable. Anything in
 * this file imports `next/headers` and `vitest.config.ts` is node-only, so a branch
 * written here is a branch no test can reach -- and the branch that matters is the one
 * that **deletes** rather than writes.
 */
export async function setTheme(formData: FormData): Promise<void> {
  const store = await cookies();
  const submitted = formData.get(THEME_FIELD);
  const choice = themeChoice(typeof submitted === "string" ? submitted : null);
  if (choice === null) {
    // Following the system is the absence of a cookie, not a third value.
    store.delete(THEME_COOKIE);
  } else {
    store.set(THEME_COOKIE, choice, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
  }
  refresh();
}

/**
 * Collapse or expand one rail, remembering it.
 *
 * Section 7 asks for both rails to collapse independently and remember their state. The
 * decision -- and in particular that expanding **deletes** the cookie rather than writing
 * `"expanded"` -- is `lib/panels.toggled`, where a test can reach it.
 *
 * An unknown panel name is ignored rather than raising. The value arrives from a form, so
 * a stray one is a bad request; changing nothing is the outcome that cannot corrupt a
 * preference the reader did express.
 */
export async function togglePanel(formData: FormData): Promise<void> {
  const submitted = formData.get(PANEL_FIELD);
  if (!isPanel(submitted)) return;

  const store = await cookies();
  const name = panelCookie(submitted);
  const next = toggled(store.get(name)?.value);
  if (next === null) {
    store.delete(name);
  } else {
    store.set(name, next, { path: "/", maxAge: ONE_YEAR, sameSite: "lax" });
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
