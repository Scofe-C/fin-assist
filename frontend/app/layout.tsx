import type { Metadata } from "next";

import { Button } from "../components/primitives/Button";

import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import { collapsedPanels } from "../lib/panels-server";
import { currentTheme } from "../lib/theme";
import { PanelToggles } from "../components/shell/PanelToggles";
import { ThemeChoice } from "../components/shell/ThemeChoice";
import { toggleLocale } from "./actions";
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
  const collapsed = await collapsedPanels();
  const t = translator(locale);

  return (
    <html
      lang={locale}
      className={`${plexSans.variable} ${plexMono.variable}`}
      {...(theme === null ? {} : { "data-theme": theme })}
    >
      <body className="antialiased">
        <header className="flex flex-wrap items-baseline gap-x-6 gap-y-2 border-b border-border px-4 py-2">
          <span className="mono text-sm font-semibold text-fg">{t("app.title")}</span>
          {/* No nav here. It moved into `AppShell`, which knows which route is
              showing -- a layout receives neither the pathname nor `searchParams` without
              becoming a client component, so the current page could not be marked. These
              were bare text links, which is how the expanded Ask panel came to have no
              visible way back. */}

          {/* Plain forms posting to server actions, so both toggles work with no
              client JavaScript at all and the next paint is already correct. A client
              toggle would have to either flash the previous palette or ship a
              blocking script to pre-empt it. */}
          <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-2">
            {/* `secondary`, the brief's stated default, and **not** `ghost`. This used
                to be ghost on the reasoning that chrome must not outweigh the figures --
                which is not what section 5 says. It says all buttons carry a 1px border,
                that secondary is the default, and that ghost is for table row actions.
                Borderless chrome did not recede politely; it stopped reading as
                pressable, and the way back from the expanded Ask panel went with it. */}
            {/* Three icon buttons rather than one cycling button. An icon reads as the
                state you are *in* while a cycling button's label has to name what a press
                will *do*, and those two conventions conflict -- see ThemeChoice. */}
            <ThemeChoice theme={theme} t={t} />
            {/* The two rail toggles, here rather than inside the rails: a control that
                hides a panel cannot live in the panel it hides, or collapsing it takes the
                control with it and there is nothing left to press. This row is present at
                every width and on every route. */}
            <PanelToggles collapsed={collapsed} t={t} />
            <form action={toggleLocale}>
              <Button type="submit">
                {/* Not translated: a language switch has to be legible to somebody who
                    cannot read the current language. */}
                {locale === "en" ? "ZH" : "EN"}
              </Button>
            </form>
          </div>
        </header>
        {/* No `<main>` here. `AppShell` owns it, because the nav rail carries the scope
            switcher and a layout cannot read `searchParams`. */}
        {children}
      </body>
    </html>
  );
}
