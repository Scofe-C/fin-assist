import Link from "next/link";

import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { BoardIcon, ChatIcon } from "./Icons";
import { ScopeSwitcher } from "./ScopeSwitcher";

/**
 * The left rail. FRONTEND_BRIEF.md section 7's first column.
 *
 * ## Why it exists now, having been deferred twice
 *
 * Unit 12 deferred it with three reasons and two of them have since expired. The scope
 * switcher had no data model -- there was no `account` table and `txn` had no account
 * column -- and Unit 13 built both, which matters because the brief puts the scope
 * switcher **at the top of the nav rail** rather than in a page. So the rail now has a
 * job it did not have: it is where "which account am I looking at" lives, and that is a
 * question about the whole application rather than about one page.
 *
 * The third reason has not expired and is honoured below: the system status block.
 *
 * ## The status block is deliberately absent, and this is the note rather than silence
 *
 * Section 7 puts streamer liveness, last tick age and worker heartbeat in this rail's
 * footer, and calls it the thing no other portfolio tracker can show. It is not here
 * because **there is no HTTP surface to read it from**. Those are probed by
 * `python -m app.health.probe <name>`, which is an exec into a container; `/readyz`
 * covers Postgres, Redis and the Alembic head only, and says nothing about a feed. The
 * remaining option is parsing `/metrics` text in the frontend, which would put a number
 * parse outside `lib/money.ts`.
 *
 * So it waits for an endpoint, and building one is a backend unit rather than something
 * to improvise here. A rail rendering three plausible-looking zeros would be worse than
 * a rail rendering nothing: this is the one place in the product whose entire purpose is
 * telling you the data is not arriving.
 *
 * ## Responsive by CSS, not by state
 *
 * Section 7 wants the labels gone between 1024 and 1280 and the whole thing gone below
 * 768. Both are media queries here rather than a stored collapse: `hidden lg:block` on
 * the rail and `hidden xl:inline` on each label. A manual collapse toggle is a third
 * preference cookie and a third server action for a problem the viewport already
 * answers, so it is deferred with that as the reason rather than as an oversight.
 *
 * Below 768 the rail disappears entirely and the top bar keeps the two links, so no
 * route becomes unreachable -- which is the only thing a disappearing rail must not do.
 */
export function NavRail({
  accounts,
  scope,
  active,
  t,
}: {
  accounts: readonly Account[];
  /** The `?account=` value in force, or null for the combined view. */
  scope: number | null;
  /** Which route is showing, so the rail can mark it. */
  active: "board" | "chat";
  t: Translate;
}) {
  return (
    <nav
      aria-label={t("nav.label")}
      // A hairline on the right rather than a fill: the rail is chrome and the figures
      // are the content, which is the whole argument of section 2.
      className="hidden shrink-0 border-r border-border px-3 py-4 lg:block xl:w-[132px]"
    >
      {/* Scope first, because it qualifies everything below it -- every figure on every
          page is "under this scope", so a switcher placed after the links would read as
          a property of whichever page happened to be open. */}
      <div className="mb-5">
        <h2 className="label mb-1.5 hidden xl:block">{t("scope.label")}</h2>
        <ScopeSwitcher accounts={accounts} current={scope} t={t} stacked />
      </div>

      <ul className="space-y-0.5">
        <RailLink href="/" active={active === "board"} label={t("nav.board")}>
          <BoardIcon />
        </RailLink>
        <RailLink href="/chat" active={active === "chat"} label={t("nav.chat")}>
          <ChatIcon />
        </RailLink>
      </ul>
    </nav>
  );
}

function RailLink({
  href,
  active,
  label,
  children,
}: {
  href: string;
  active: boolean;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <li>
      <Link
        href={href}
        // `aria-current="page"` is the real signal. The ink weight is the visual one, and
        // there is no hue in either: this is navigation, not money.
        aria-current={active ? "page" : undefined}
        // The label is always in the DOM and only visually hidden at narrow widths, so
        // the accessible name never depends on the viewport. `aria-label` on the anchor
        // would be the tempting shortcut and it would make the visible text redundant
        // with a second source of truth.
        title={label}
        className={
          "flex items-center gap-2 rounded-control px-2 py-1.5 text-sm " +
          "focus-visible:outline-2 focus-visible:outline-offset-2 " +
          "focus-visible:outline-fg-interactive " +
          (active ? "bg-rule font-medium text-fg" : "text-fg-muted hover:text-fg")
        }
      >
        {children}
        <span className="hidden xl:inline">{label}</span>
      </Link>
    </li>
  );
}
