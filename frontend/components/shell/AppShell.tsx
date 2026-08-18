import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { NavGroup } from "./NavGroup";
import { NavRail } from "./NavRail";

/**
 * The three-column frame from FRONTEND_BRIEF.md section 7: nav rail, content, Ask rail.
 *
 * ## Why this is a component the pages render, and not the layout
 *
 * The obvious home is `app/layout.tsx`, and it cannot be: **a layout does not receive
 * `searchParams` in the App Router.** The nav rail carries the scope switcher, the scope
 * is `?account=`, and a layout cannot read it. The three ways out are all worse than
 * this one -- reading the scope from a cookie contradicts the brief's reason for putting
 * it in the URL (shareable, and the Ask panel can see it), making the rail a client
 * component to reach `useSearchParams` ships JavaScript for chrome, and duplicating the
 * rail in both pages duplicates it.
 *
 * So the layout keeps `<html>`, `<body>` and the top bar -- everything that genuinely
 * does not depend on the route's parameters -- and this owns `<main>`.
 *
 * ## The Ask rail is a slot rather than a fixture
 *
 * `ask` is optional. The board passes one; a page that *is* the conversation does not,
 * because a rail duplicating the page it sits on is chrome pretending to be content.
 * Section 9 says the panel is "present on every page", and `/chat` is where it is
 * present as the whole page.
 */
export function AppShell({
  accounts,
  scope,
  active,
  ask,
  t,
  children,
}: {
  accounts: readonly Account[];
  scope: number | null;
  active: "board" | "chat";
  ask?: React.ReactNode;
  t: Translate;
  children: React.ReactNode;
}) {
  return (
    <div className="flex items-stretch">
      <NavRail accounts={accounts} scope={scope} active={active} t={t} />

      {/* `min-w-0` is load-bearing: a flex child defaults to `min-width: auto`, so the
          holdings table's fixed `ch` widths would push the whole row wider than the
          viewport instead of the table scrolling inside its own column. */}
      <main className="min-w-0 flex-1 px-4 py-4">
        {/* The same `NavGroup`, horizontally, for the widths where the rail is hidden.
            One component in two orientations rather than two treatments: the previous
            arrangement had bare text links in the top bar and borderless rows in the
            rail, so the current route was marked in one place and not the other. */}
        <div className="mb-4 lg:hidden">
          <NavGroup active={active} orientation="row" t={t} />
        </div>
        {children}
      </main>

      {ask === undefined ? null : (
        <aside
          aria-label={t("ask.label")}
          // 320px at full width, per section 7, and gone below 1280 -- Ask collapses
          // before the nav rail because an icon rail is still usable and a 120px chat is
          // not. Below that width the whole panel is reachable at /chat, which is why it
          // can be dropped rather than shrunk.
          className="hidden w-[320px] shrink-0 border-l border-border px-3 py-4 xl:block"
        >
          {ask}
        </aside>
      )}
    </div>
  );
}
