import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import type { Panel } from "../../lib/panels";
import { AskButton } from "./AskButton";
import { NavRail, type ActivePage } from "./NavRail";

/**
 * The three-column frame from FRONTEND_BRIEF.md section 7: nav rail, content, chat rail.
 *
 * ## Why this is a component the pages render, and not the layout
 *
 * The obvious home is `app/layout.tsx`, and it cannot be: **a layout does not receive
 * `searchParams` in the App Router.** The nav rail carries the scope switcher, the scope
 * is `?account=`, and a layout cannot read it. The three ways out are all worse than
 * this one -- reading the scope from a cookie contradicts the brief's reason for putting
 * it in the URL (shareable, and the chat panel can see it), making the rail a client
 * component to reach `useSearchParams` ships JavaScript for chrome, and duplicating the
 * rail in both pages duplicates it.
 *
 * So the layout keeps `<html>`, `<body>` and the top bar -- everything that genuinely
 * does not depend on the route's parameters -- and this owns `<main>`.
 *
 * ## The chat rail is a slot rather than a fixture
 *
 * `chat` is optional. The board passes one; a page that *is* the conversation does not,
 * because a rail duplicating the page it sits on is chrome pretending to be content.
 * Section 9 says the panel is "present on every page", and `/chat` is where it is
 * present as the whole page.
 */
export function AppShell({
  accounts,
  scope,
  active,
  chat,
  collapsed,
  t,
  children,
}: {
  accounts: readonly Account[];
  scope: number | null;
  active: ActivePage | "chat";
  chat?: React.ReactNode;
  /**
   * Which rails the reader has put away. Read from cookies by the caller rather than here,
   * because the toggles live in the layout and the panels live here -- one read, two
   * consumers, and neither can be the other's source.
   */
  collapsed: Record<Panel, boolean>;
  t: Translate;
  children: React.ReactNode;
}) {
  return (
    // `min-h` so both rail hairlines run the height of the viewport. Without it the
    // flex row is only as tall as its content, and on a short page the borders stopped
    // part-way down -- which reads as an unfinished rail rather than as a short page.
    <div className="flex min-h-[calc(100vh-3rem)] items-stretch">
      {collapsed.rail ? null : (
        <NavRail accounts={accounts} scope={scope} active={active} t={t} />
      )}

      {/* `min-w-0` is load-bearing: a flex child defaults to `min-width: auto`, so the
          holdings table's fixed `ch` widths would push the whole row wider than the
          viewport instead of the table scrolling inside its own column.

          `content-column` makes this a container query context, and that is the fix for
          the defect this unit exists for. The two rails collapse independently and are
          also removed by a cookie, so one viewport is several different content widths --
          measured, 1280px is a 794px container with both rails docked and 1112px with the
          Ask rail put away. The holdings table decides how many columns to show from the
          width it has rather than from the width of the window, because a viewport media
          query cannot tell those two apart.

          `pb-20` below 1024, because that is where the Ask control floats over the bottom
          right corner. Rendering it found the last holding sitting underneath it; a fixed
          control does not reserve its own space, so the scroll container has to. */}
      <main className="content-column min-w-0 flex-1 px-4 pt-4 pb-20 lg:pb-4">{children}</main>

      {/* Below 1024 the Ask panel leaves the flow, per section 7, and is reached as a
          floating control rather than a docked column. It is deliberately outside the
          `collapsed.chat` branch below: the cookie says "do not dock the rail", and hiding
          the only way to the panel on a narrow screen because of a choice made on a wide
          one would take the feature away rather than the column. */}
      {chat === undefined ? null : <AskButton scope={scope} t={t} />}

      {chat === undefined || collapsed.chat ? null : (
        <aside
          aria-label={t("nav.chat")}
          // 320px, docked from 1024 up. Section 7's table keeps the Ask rail docked
          // through the 1024-1280 band and collapses the *nav* rail to icons there
          // instead -- "Ask collapses before the nav rail" is about the 768-1024 band,
          // where it leaves the flow entirely for a drawer.
          //
          // This was `xl:block`, so the rail vanished at 1279 and came back at 1280, and
          // the nav rail kept its full width in a band the brief gives to icons. That is
          // the inversion the reported layout complaint was about: the content column got
          // *narrower* as the window got wider, which is why a table that fitted at 1279
          // collapsed at 1280.
          className="hidden w-[320px] shrink-0 border-l border-border px-3 py-4 lg:block"
        >
          {chat}
        </aside>
      )}
    </div>
  );
}
