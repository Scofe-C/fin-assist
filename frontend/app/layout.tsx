import type { Metadata } from "next";

import { Button } from "../components/primitives/Button";

import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import { collapsedPanels } from "../lib/panels-server";
import { railWidth } from "../lib/rail-width-server";
import { currentTheme } from "../lib/theme";
import { BrandToggle } from "../components/shell/BrandToggle";
import { ChatIcon } from "../components/shell/Icons";
import { PanelToggle } from "../components/shell/PanelToggles";
import { ThemeChoice } from "../components/shell/ThemeChoice";
import { toggleLocale } from "./actions";
import { plexMono, plexSans } from "./fonts";
import "./globals.css";

export const metadata: Metadata = {
  title: "fin-assist",
  description: "Personal finance assistant",
};

/**
 * One hairline header: the wordmark, which is also the nav rail's toggle, and the three
 * display preferences.
 *
 * Both of section 7's rails exist now and live in `AppShell`; what is still absent from
 * the nav rail is its **system status block**, because streamer liveness and last tick age
 * have no HTTP surface -- they are probed by `python -m app.health.probe`, and parsing
 * `/metrics` text in the frontend would be a number parse outside `lib/money.ts`.
 *
 * ## The two toggles are in the two corners, and that is not symmetry for its own sake
 *
 * They were both on the right, which put the pair of controls that resize the left column
 * on the opposite side of the screen from it. Each one now sits above or beside the panel
 * it discloses: the wordmark on the left (`BrandToggle`), the Ask icon on the right. What
 * has not changed is that neither lives *inside* its panel -- collapsing a panel would take
 * its own control with it.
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
  const rail = await railWidth();
  const t = translator(locale);

  return (
    <html
      lang={locale}
      className={`${plexSans.variable} ${plexMono.variable}`}
      {...(theme === null ? {} : { "data-theme": theme })}
      // The chat rail's width, carried to `AppShell` as a custom property rather than as
      // a prop. `AppShell` is rendered by seven pages and this is the one server
      // component that renders `<html>`, so a property costs one edit and reaches the
      // first paint -- which is the whole point. A width applied from a client effect
      // would render the rail at 420 and then jump, and `RailResizer` sets this same
      // property during a drag, so there is exactly one thing that decides the width.
      style={{ "--rail-w": `${rail}px` } as React.CSSProperties}
    >
      <body className="antialiased">
        <header className="flex flex-wrap items-baseline gap-x-6 gap-y-2 border-b border-border px-4 py-2">
          {/* The wordmark is the nav rail's toggle -- leftmost corner, directly above the
              column it discloses. It used to be inert text with the rail's control on the
              far right, which is what the report "the sidebar button is still not on the
              left" was about. `BrandToggle` owns both of its renderings, because below
              1024 there is no rail to disclose and it is plain text there. */}
          <BrandToggle collapsed={collapsed.rail} t={t} />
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
            {/* The Ask rail's toggle, on the same side as the rail it discloses -- its
                pair, the nav rail's, is the wordmark on the left. Outside the panel rather
                than inside it, because a control that hides a panel cannot live in the
                panel it hides: collapsing it would take the control with it and leave
                nothing to press. */}
            <PanelToggle panel="chat" collapsed={collapsed.chat} t={t}>
              <ChatIcon />
            </PanelToggle>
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
