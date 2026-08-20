"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";

import { postAck } from "../lib/server/alerts";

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
 * The two preference cookies' only writers, and -- since Unit 18 -- the one action that
 * writes to the API rather than to a cookie.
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


/**
 * Acknowledge one firing alert, then land back on the page that asked.
 *
 * ## Why this is a server action rather than a route handler
 *
 * `app/api/chat/` is the frontend's only route handler and its docstring says why: SSE has
 * to stream to the browser, so something must sit in the middle. Nothing here streams. A
 * form submission is the pattern this file already uses for both preference toggles, and it
 * brings the same property -- it works with **no client JavaScript**, and the next paint is
 * already correct because `revalidatePath` re-renders the server tree rather than leaving
 * the browser to reconcile.
 *
 * ## The three fields, and why none of them has a default
 *
 * An alert's identity is the (rule, instrument) pair: `alert_state` has no surrogate key,
 * because a rule carries no instrument and fans out over the T1 watchlist. A missing symbol
 * cannot mean "the portfolio-scoped one" -- that would make an absence carry a value, which
 * is the sentinel hazard this project has paid for in Python and in Lua. So a submission
 * missing either half changes nothing at all.
 *
 * `account` is carried because the redirect lands on a **filtered** view. Dropping it would
 * silently change what every figure on the page is about, which is the rule `board.scopeHref`
 * exists for -- and it is the one thing in this write path that no unit test can see.
 *
 * ## The outcome travels in the URL, not in a flash cookie
 *
 * The ack has four outcomes and three of them are not "done": already acknowledged, not
 * firing, and a rule that no longer exists. A redirect that said nothing would leave a reader
 * pressing a button that appears to do nothing, so `?ack=` carries the token and the page
 * renders the sentence for it. A cookie would work and would then have to be cleared, which
 * is a second write and a state that can be left behind.
 *
 * The token is passed through **unvalidated** on purpose: `ackOutcomeKey` falls back to one
 * sentence for anything it does not recognise, so a hand-edited URL produces a vague message
 * rather than a crash, and a new backend outcome shows up as unrecognised rather than as
 * silence.
 */
export async function acknowledgeAlert(formData: FormData): Promise<void> {
  const one = (name: string): string | null => {
    const value = formData.get(name);
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const rule = one("rule");
  const symbol = one("symbol");
  const account = one("account");
  if (rule === null) return;
  // A form with no symbol is the portfolio-scoped ack, and it has to be told apart
  // from a form that lost its symbol. `scope` is submitted explicitly by the form
  // rather than inferred from the absence, so a truncated post is still refused --
  // the same rule `parseSelection` follows for the URL.
  const portfolio = one("scope") === "portfolio";
  if (symbol === null && !portfolio) return;

  const result = await postAck(rule, portfolio ? undefined : (symbol ?? undefined));
  const query = new URLSearchParams();
  if (account !== null) query.set("account", account);
  query.set("rule", rule);
  if (portfolio) {
    query.set("scope", "portfolio");
  } else if (symbol !== null) {
    query.set("symbol", symbol);
  }
  // `ok: false` is a transport failure rather than an outcome the API reported, and the two
  // must not read alike: the API answering "not firing" is an answer, and the API not
  // answering is not. `fetchJson`'s discriminated union exists for exactly this reason.
  query.set("ack", result.ok ? result.data.outcome : "unreachable");

  refresh();
  redirect(`/alerts?${query.toString()}`);
}
