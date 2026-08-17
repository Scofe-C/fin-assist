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

const CATALOGUES: Record<Locale, Record<string, string>> = { en, zh };

export function isLocale(value: string | undefined): value is Locale {
  return value !== undefined && (LOCALES as readonly string[]).includes(value);
}

/**
 * Look up a key, substituting `{name}` placeholders.
 *
 * A missing key renders as the key itself. That is deliberate: it is visible in
 * the page, it is greppable, and it cannot crash a render -- whereas throwing
 * would take down a whole page over a copy edit.
 */
export function translate(
  locale: Locale,
  key: string,
  vars: Record<string, string | number> = {},
): string {
  const template = CATALOGUES[locale][key] ?? CATALOGUES[DEFAULT_LOCALE][key] ?? key;
  return template.replace(/\{(\w+)\}/g, (whole, name: string) =>
    name in vars ? String(vars[name]) : whole,
  );
}

/** A bound translator, so components take one function rather than a locale. */
export type Translate = (key: string, vars?: Record<string, string | number>) => string;

export function translator(locale: Locale): Translate {
  return (key, vars) => translate(locale, key, vars);
}
