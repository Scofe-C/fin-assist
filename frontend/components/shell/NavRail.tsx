import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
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

      {/* No page links yet, and that is a decision rather than an omission.
          `/chat` is **not** a page beside the board -- `page-ask.md` says the rail and
          `/chat` are one component at two widths, so it is the chat panel expanded, and its
          control belongs on the right beside the panel it grows. It was a nav item here,
          which put the pair of controls that resize one panel on the opposite side of the
          screen from it; the reported symptom was that the expansion could not be undone.
          `ChatHeader` owns both directions now.
          That leaves exactly one real page, and a chooser with one option is a control
          that lies about the shape of what is behind it -- the same rule `ScopeSwitcher`
          applies to itself when there is a single account. Links land here with the second
          page, which is `/holdings`. */}
    </div>
  );
}
