/**
 * UI copy, read from a catalogue rather than written into components.
 *
 * The reason is not that a locale switcher is imminent. It is that
 * `scripts/check_ascii_source.py` scans `frontend/app` and `frontend/lib`, and the
 * design calls for Chinese labels -- so copy either lives outside those roots or
 * gets written as `\uXXXX` escapes, and `lib/money.ts` already shows how
 * unreadable the second option becomes at one em dash.
 *
 * `frontend/messages/` is deliberately not a scanned root. That is the gate's own
 * position, not a loophole: its docstring says bilingual UI copy is a Block 06
 * i18n concern with nothing to do with the language the source is written in, and
 * the failure the gate exists for was non-ASCII in *config* files read with
 * `configparser` on a GBK machine. A JSON catalogue is neither source nor config.
 *
 * English lives in the catalogue too, so there is exactly one place copy lives and
 * `app/**` stays ASCII by construction rather than by anyone remembering.
 */

import en from "../messages/en.json";
import zh from "../messages/zh.json";

export const LOCALES = ["en", "zh"] as const;
export type Locale = (typeof LOCALES)[number];
export const DEFAULT_LOCALE: Locale = "en";

export type Messages = Record<string, string>;

const CATALOGUES: Record<Locale, Messages> = { en, zh };

export function isLocale(value: string | undefined): value is Locale {
  return value !== undefined && (LOCALES as readonly string[]).includes(value);
}

/**
 * One locale's copy, for handing to a client component as a prop.
 *
 * A client component could import both catalogues instead, and the size would not
 * matter -- but then every page ships copy for a language it is not rendering, and
 * the boundary stops saying which strings a component actually uses.
 */
export function catalogue(locale: Locale): Messages {
  return { ...CATALOGUES[DEFAULT_LOCALE], ...CATALOGUES[locale] };
}

/**
 * A named subset of one locale's copy, for a client component that needs a handful of keys.
 *
 * `catalogue()` is right for `ChatClient`, which renders arbitrary prose. It is wrong for a
 * countdown that reads six strings: 291 of them would cross the boundary and the props would
 * stop saying which copy the component actually uses. So each island exports its own key list
 * and the server picks it -- which also means a key it forgot renders as the key on the page
 * rather than silently resolving because everything happened to be there.
 *
 * A missing key is simply absent from the result, and `makeTranslate` then renders it as
 * itself. Throwing here would take a page down over a copy edit, which is the reasoning that
 * module already documents.
 */
export function pick(locale: Locale, keys: readonly string[]): Messages {
  const all = catalogue(locale);
  const out: Messages = {};
  for (const key of keys) {
    if (key in all) out[key] = all[key];
  }
  return out;
}

/** A bound translator, so components take one function rather than a locale. */
export type Translate = (key: string, vars?: Record<string, string | number>) => string;

/**
 * Build a translator over a catalogue.
 *
 * A missing key renders as the key itself. That is deliberate: it is visible in
 * the page, it is greppable, and it cannot crash a render -- whereas throwing would
 * take a whole page down over a copy edit. A `{name}` with no matching variable is
 * left as written, for the same reason.
 */
export function makeTranslate(messages: Messages): Translate {
  return (key, vars = {}) =>
    (messages[key] ?? key).replace(/\{(\w+)\}/g, (whole, name: string) =>
      name in vars ? String(vars[name]) : whole,
    );
}

export function translator(locale: Locale): Translate {
  return makeTranslate(catalogue(locale));
}
