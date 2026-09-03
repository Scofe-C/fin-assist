import type { Account } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import type { Panel } from "../../lib/panels";
import { RAIL_MAX_PX, RAIL_MIN_PX, RAIL_STEP_PX } from "../../lib/rail-width";
import { railWidth } from "../../lib/rail-width-server";
import { AskButton } from "./AskButton";
import { NavRail, type ActivePage } from "./NavRail";
import { RailResizer } from "./RailResizer";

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
export async function AppShell({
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
  // Read here as well as in the layout, the same shape `collapsedPanels` has and for the
  // same reason: the layout renders the width into `--rail-w` so the first paint is right,
  // and the handle needs the number itself for `aria-valuenow`. One read, two consumers,
  // and neither can be the other's source. Reading it rather than taking a prop keeps the
  // seven pages that render this shell untouched.
  const rail = await railWidth();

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
          measured, 1280px is a 670px container with both rails docked and 1090px with the
          Ask rail put away. The holdings table decides how many columns to show from the
          width it has rather than from the width of the window, because a viewport media
          query cannot tell those two apart.

          `pb-20` below **1280**, because that is where the Ask control floats over the
          bottom right corner. Rendering it found the last holding sitting underneath it;
          a fixed control does not reserve its own space, so the scroll container has to.
          The threshold moved with the rail: it was `lg:pb-4`, and leaving it there would
          have put the floating control on top of the last row through the whole
          1024-1280 band -- the same defect, in the band that just gained the control. */}
      <main className="content-column min-w-0 flex-1 px-4 pt-4 pb-20 xl:pb-4">{children}</main>

      {/* Below 1024 the Ask panel leaves the flow, per section 7, and is reached as a
          floating control rather than a docked column. It is deliberately outside the
          `collapsed.chat` branch below: the cookie says "do not dock the rail", and hiding
          the only way to the panel on a narrow screen because of a choice made on a wide
          one would take the feature away rather than the column. */}
      {chat === undefined ? null : <AskButton scope={scope} t={t} />}

      {chat === undefined || collapsed.chat ? null : (
        <aside
          aria-label={t("nav.chat")}
          // Docked from **1280** up, at whatever width the reader last dragged it to --
          // `--rail-w`, set by `app/layout.tsx` from the cookie so it is right in the
          // first paint. The default and the bounds are `lib/rail-width.ts`, and the
          // shell arithmetic that used to sit in a test as a literal lives there too: it
          // said 320 while the class said 420, and the assertion checking the column
          // budget against it stayed green for being wrong in the safe direction.
          //
          // 420 by default, up from the 320 it shipped with, because a reader reported
          // the panel as too small to use: a chat surface has to hold a paragraph of
          // prose and a findings table, and at 320 an answer wrapped every six words.
          // The content column pays for it, and the container query is what makes that
          // safe -- the holdings table sheds a column from the width it actually has
          // rather than from the window's, so a narrower column is a tier change and
          // not an overflow.
          //
          // Docked from 1280 up, which Unit 24 moved from 1024 after
          // measuring what the 1024-1280 band actually did. Section 7 used to keep the
          // rail docked through that band; it now says the rail leaves the flow there
          // too, and the reason is that the band was not paying the cost the brief had
          // accepted. Unit 14 recorded it as "scrolls about a hundred pixels". Measured
          // at 1023, 1024 and 1100 against a settled market it does not scroll: five
          // pairs of overlapping text per width, the freshness chip painted over the
          // quantity column, and the overflow unreachable under `overflow-x: visible`.
          //
          // This was `lg:block` for a reason that has since been fixed elsewhere. As
          // `xl:block` it once vanished at 1279 and returned at 1280 while the *nav*
          // rail kept its full width in a band the brief gives to icons -- so the
          // content column got narrower as the window got wider. That inversion was the
          // nav rail being visible from 1024 and sized only from 1280; `NavRail` now
          // declares `lg:w-[38px] xl:w-[132px]`, so it is sized in both bands and the
          // inversion does not come back with this line.
          //
          // A rail appearing at 1280 still narrows the content column at that boundary,
          // and that is inherent to docking anything rather than a defect: the tier is
          // decided by the container, so the table sheds a column instead of overflowing.
          // No vertical padding here any more: the rail pins itself to the viewport and
          // has to know its own height exactly, and padding on this element is height it
          // cannot see. `ChatRail` carries the `py-4` inside its pinned box instead.
          className="relative hidden w-[var(--rail-w)] shrink-0 border-l border-border px-3 xl:block"
        >
          <RailResizer
            width={rail}
            min={RAIL_MIN_PX}
            max={RAIL_MAX_PX}
            step={RAIL_STEP_PX}
            label={t("nav.chat_width")}
          />
          {chat}
        </aside>
      )}
    </div>
  );
}
