import type { Metadata } from "next";
import Link from "next/link";

import { Button } from "../components/primitives/Button";

import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import { nextTheme } from "../lib/prefs";
import { currentTheme } from "../lib/theme";
import { cycleTheme, toggleLocale } from "./actions";
import { plexMono, plexSans } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  title: "fin-assist",
  description: "Personal finance assistant",
};

/**
 * One hairline header, now carrying the two display preferences.
 *
 * Still no sidebar and no Ask rail. FRONTEND_BRIEF.md section 7 designs a 132px nav
 * rail and a 320px Ask rail, and both are deferred rather than forgotten: there are
 * two routes, a rail holding two links is the chrome-outweighing-content problem this
 * file has always warned about, and the rail's stated reason for existing -- the
 * system status block, with streamer liveness and last tick age -- has no HTTP surface
 * to read. Those are probed by `python -m app.health.probe`, and parsing `/metrics`
 * text in the frontend would be a number parse outside `lib/money.ts`.
 *
 * The scope switcher from the same section is deferred for a harder reason: there is
 * no `account` table and `txn` has no account column, so a switcher would offer one
 * option and imply a dimension the data does not have.
 *
 * ## The theme attribute is server-rendered, and its absence is meaningful
 *
 * `data-theme` is spread in conditionally, so no choice means **no attribute** rather
 * than an empty one. `data-theme=""` still matches `[data-theme]`, which would stop
 * `styles/tokens.css`'s `:root:not([data-theme])` matching and silently kill the
 * follow-the-system branch -- a dark-preferring machine would get the light palette
 * with nothing in the markup looking wrong.
 *
 * Rendering it here rather than from a client effect is what avoids both a flash of
 * the wrong palette and a blocking inline script. This costs nothing extra: the route
 * was already dynamic, because reading the locale cookie already made it so.
 *
 * The font `variable` classes go on `<html>`, not `<body>`. They *define* the two
 * custom properties, and `tokens.css` reads them from `:root`.
 */
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const locale = await currentLocale();
  const theme = await currentTheme();
  const t = translator(locale);

  return (
    <html
      lang={locale}
      className={`${plexSans.variable} ${plexMono.variable}`}
      {...(theme === null ? {} : { "data-theme": theme })}
    >
      <body className="antialiased">
        <header className="flex items-baseline gap-6 border-b border-border px-4 py-2">
          <span className="mono text-sm font-semibold text-fg">{t("app.title")}</span>
          <nav className="label flex gap-4">
            <Link className="hover:text-fg" href="/">
              {t("nav.board")}
            </Link>
            <Link className="hover:text-fg" href="/chat">
              {t("nav.chat")}
            </Link>
          </nav>

          {/* Plain forms posting to server actions, so both toggles work with no
              client JavaScript at all and the next paint is already correct. A client
              toggle would have to either flash the previous palette or ship a
              blocking script to pre-empt it. */}
          <div className="ml-auto flex items-center gap-2">
            {/* `ghost` because these are chrome: no border at rest, one on hover, so a
                row of controls in the header does not outweigh the figures below it.
                Using the primitive rather than a raw `<button>` is the point -- a
                variant with no consumer is a variant nobody has looked at. */}
            <form action={cycleTheme}>
              <Button type="submit" variant="ghost" title={t("prefs.theme.hint")}>
                {/* The label names what a press will *do*, not the current state. A
                    three-stop cycle -- system, light, dark -- because "follow the
                    system" is only reachable if the control offers it, and a two-way
                    switch would let a user leave that state and never return. */}
                {t(`prefs.theme.next.${nextTheme(theme) ?? "system"}`)}
              </Button>
            </form>
            <form action={toggleLocale}>
              <Button type="submit" variant="ghost">
                {/* Not translated: a language switch has to be legible to somebody who
                    cannot read the current language. */}
                {locale === "en" ? "ZH" : "EN"}
              </Button>
            </form>
          </div>
        </header>
        <main className="px-4 py-4">{children}</main>
      </body>
    </html>
  );
}
