import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import type { Panel } from "../../lib/panels";
import { NavRail } from "./NavRail";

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
  active: "board" | "chat";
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
    <div className="flex items-stretch">
      {collapsed.rail ? null : (
        <NavRail accounts={accounts} scope={scope} active={active} t={t} />
      )}

      {/* `min-w-0` is load-bearing: a flex child defaults to `min-width: auto`, so the
          holdings table's fixed `ch` widths would push the whole row wider than the
          viewport instead of the table scrolling inside its own column. */}
      <main className="min-w-0 flex-1 px-4 py-4">{children}</main>

      {chat === undefined || collapsed.chat ? null : (
        <aside
          aria-label={t("nav.chat")}
          // 320px at full width, per section 7, and gone below 1280 -- the chat rail collapses
          // before the nav rail because an icon rail is still usable and a 120px chat is
          // not. Below that width the whole panel is reachable at /chat, which is why it
          // can be dropped rather than shrunk.
          className="hidden w-[320px] shrink-0 border-l border-border px-3 py-4 xl:block"
        >
          {chat}
        </aside>
      )}
    </div>
  );
}
