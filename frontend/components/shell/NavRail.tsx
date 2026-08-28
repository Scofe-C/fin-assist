import Link from "next/link";

import { scopeHref, type Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { buttonClass } from "../primitives/Button";
import { BellIcon, BoardIcon, DocIcon, RowsIcon, SlidersIcon } from "./Icons";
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
 * 768. Both are media queries rather than a stored collapse: `hidden lg:block` here and
 * `hidden xl:inline` on each label inside `NavGroup`. A manual collapse toggle is a third
 * preference cookie and a third server action for a problem the viewport already answers,
 * so it is deferred with that as the reason rather than as an oversight.
 *
 * Below 1024 the rail disappears and `AppShell` renders the same `NavGroup` as a
 * horizontal row, so no route becomes unreachable -- the only thing a disappearing rail
 * must not do. The links are bordered controls in both places, which they were not: the
 * borderless version was reported as having no way back from the expanded chat panel, and
 * the way back was there the whole time.
 */
/**
 * The pages, in the order the design authority lists them.
 *
 * A value rather than two blocks of JSX, because `active` has to match exactly one of them
 * and a hard-coded list in the rail plus another in each page's `active` prop would be two
 * definitions of one set. The remaining two pages of section 7 join this list as they are
 * built -- one of them is `/chat`, deliberately absent rather than unbuilt (see below).
 */
const PAGES = [
  { key: "board", href: "/", labelKey: "nav.board", Icon: BoardIcon },
  { key: "holdings", href: "/holdings", labelKey: "nav.holdings", Icon: RowsIcon },
  // `/alerts` joins in Unit 18. `/chat` is still deliberately absent: it is the Ask panel
  // expanded, per `page-ask.md`, and listing it once is what left the expansion with no
  // visible way back.
  { key: "alerts", href: "/alerts", labelKey: "nav.alerts", Icon: BellIcon },
  // `/reports` joins in Unit 29c, and it joins here rather than being linked from a
  // page because `ActivePage` derives from this list: a route not in it cannot mark
  // itself active, which is the compile error that makes adding a page a deliberate
  // edit to one place.
  { key: "reports", href: "/reports", labelKey: "nav.reports", Icon: DocIcon },
  // `/settings` joins in Unit 30b. It is the sixth page of
  // `docs/blocks/06-frontend.md`'s list and was never in the brief's section 7 shell
  // -- `page-settings.md` is written against that gap. It goes last because it is
  // the only route here that is not a view of the portfolio.
  // `prefetch: false` is the only entry that carries it, and it is not about
  // bandwidth. Rendering `/settings` **writes** -- `seen_at` on every card it
  // draws -- so a prefetch triggered by a hover would record that somebody had
  // seen five preferences they never looked at, which is exactly the evidence the
  // forbidden tier is made of. Measured on this build: a prefetch request answers
  // 307 and never runs the page. That is Next's behaviour today rather than a
  // guarantee, and this prop is what makes it one.
  {
    key: "settings",
    href: "/settings",
    labelKey: "nav.settings",
    Icon: SlidersIcon,
    prefetch: false,
  },
] as const;

export type ActivePage = (typeof PAGES)[number]["key"];

export function NavRail({
  accounts,
  scope,
  active,
  t,
}: {
  accounts: readonly Account[];
  /** The `?account=` value in force, or null for the combined view. */
  scope: number | null;
  /** Which route is showing, so the rail can mark it. `chat` marks none of them. */
  active: ActivePage | "chat";
  t: Translate;
}) {
  return (
    // A plain container, not a `<nav>`. `NavGroup` and `ScopeSwitcher` each provide their
    // own landmark, and wrapping them in a third one labelled the same as `NavGroup`
    // would announce two navigations with one name -- worse than none, because a screen
    // reader user cannot tell which is which.
    //
    // A hairline on the right rather than a fill: the rail is chrome and the figures are
    // the content, which is the whole argument of section 2.
    // A declared width in **every** band it is visible in, which is the defect this
    // unit fixes on this file. It was `lg:block xl:w-[132px]`: visible from 1024 and
    // sized only from 1280, so between those widths it was a `shrink-0` flex item
    // auto-sized to its longest account name -- squeezing the content column by an
    // amount that depended on the data in it.
    //
    // 38px between 1024 and 1280 is section 7's icon rail, and it is load-bearing rather
    // than cosmetic: it returns 94px to the content column in exactly the band where the
    // Ask rail is docked and the holdings table has the least room.
    <div
      className={
        "hidden shrink-0 border-r border-border py-4 lg:block " +
        "lg:w-[38px] lg:px-1.5 xl:w-[132px] xl:px-3"
      }
    >
      {/* Scope first, because it qualifies everything below it -- every figure on every
          page is "under this scope", so a switcher placed after the links would read as
          a property of whichever page happened to be open. */}
      <div className="mb-5">
        <h2 className="label mb-1.5 hidden xl:block">{t("scope.label")}</h2>
        <ScopeSwitcher
          accounts={accounts}
          current={scope}
          t={t}
          basePath={active === "chat" ? "/chat" : "/"}
          stacked
        />
      </div>

      {/* The page links, which this rail carried none of until `/holdings` existed: a
          chooser with one option is a control that lies about the shape of what is behind
          it, the same rule `ScopeSwitcher` applies to itself when there is a single
          account. `/chat` is deliberately **not** in this list -- `page-ask.md` says the
          rail and `/chat` are one component at two widths, so it is the Ask panel expanded
          rather than a page beside these, and its controls belong beside the panel they
          resize. It was a nav item here once, which is how the expansion came to have no
          visible way back. */}
      <nav aria-label={t("nav.pages")}>
        <ul className="space-y-1">
          {PAGES.map((page) => (
            <li key={page.href}>
              <PageLink page={page} active={active === page.key} scope={scope} t={t} />
            </li>
          ))}
        </ul>
      </nav>
    </div>
  );
}

/**
 * One page, at both of the rail's widths.
 *
 * The label is hidden below 1280 and the icon is not, which is what makes section 7's 38px
 * icon rail an icon rail. The accessible name comes from the visible text at both widths --
 * `title` and `aria-label` carry it when the text is hidden, because an icon-only link with
 * no name is announced as "link".
 *
 * `buttonClass` rather than hand-rolled classes: a `<Link>` that acts as a control has to
 * read as one, and section 5's numbers have one home. The active page is `primary`, which is
 * the one fill per view this page spends -- and `aria-current` carries the same fact for a
 * reader who cannot see it.
 */
function PageLink({
  page,
  active,
  scope,
  t,
}: {
  page: (typeof PAGES)[number];
  active: boolean;
  scope: number | null;
  t: Translate;
}) {
  const label = t(page.labelKey);
  return (
    <Link
      // The scope travels with the link, or moving between two pages would silently change
      // what the figures on them are about. `scopeHref` is the one place that is decided.
      href={scopeHref(page.href, scope)}
      // Only `/settings` sets it, and the list above says why. `undefined` is
      // Next's default rather than `true`, so every other entry is unaffected.
      prefetch={"prefetch" in page ? page.prefetch : undefined}
      aria-current={active ? "page" : undefined}
      aria-label={label}
      title={label}
      className={buttonClass(
        active ? "primary" : "secondary",
        "w-full justify-start gap-2 px-2 xl:px-3",
      )}
    >
      <page.Icon />
      <span className="hidden xl:inline">{label}</span>
    </Link>
  );
}
