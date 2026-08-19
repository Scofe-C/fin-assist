import Link from "next/link";

import { scopeHref } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { buttonClass } from "../primitives/Button";
import { ExpandIcon } from "./Icons";

/**
 * The Ask panel's way in below 1024px, where FRONTEND_BRIEF.md section 7 takes it out of
 * the flow: "Ask leaves the flow: floating button".
 *
 * ## It navigates rather than opening a drawer, and that is a decision
 *
 * Section 7 says "floating button, opens as a right drawer", and this opens `/chat`
 * instead. The reason is a constraint the brief could not have known about, and it is not
 * a shortcut:
 *
 * A drawer has to render `ChatClient`, and the docked rail already renders one. Two
 * instances is two independent state machines -- each with its own `sessionStorage` run-id
 * recovery and its own 2s polling loop -- so a turn started in one would be invisible to
 * the other, and both would try to recover the same run on mount. `page-ask.md`'s own
 * claim is that the rail and `/chat` are **one component at two widths**; two live copies
 * of it at one width is the opposite of that.
 *
 * Rendering the panel once and re-parenting it by CSS is not available either: an element
 * cannot be a docked `<aside>` at one width and a `<details>` drawer at another, and
 * `<details open>` cannot be forced open by a media query.
 *
 * So below the docked width the Ask panel is reached at `/chat`, which is where the whole
 * panel lives anyway -- `/chat` is the Ask panel expanded, not a page beside the board.
 * The reader gets the full-size version rather than a 320px one on a 900px screen, which
 * is the better of the two outcomes regardless of the constraint.
 *
 * ## Scope travels with it
 *
 * Through `scopeHref`, like every other route into the panel. An answer about one account
 * is wrong under another, so losing `?account=` on the way in would silently change what
 * the question is about -- the same reason the expand and collapse pair both go through
 * it.
 */
export function AskButton({ scope, t }: { scope: number | null; t: Translate }) {
  return (
    <Link
      href={scopeHref("/chat", scope)}
      // `fixed` and the only `z-index` in the product. Both are load-bearing here and
      // neither is used anywhere else: this is the one control that has to float above
      // content rather than take space from it, which is what "leaves the flow" means.
      //
      // `xl:hidden` because from 1280 up the rail is docked and this would be a second
      // control for a panel already on screen. It was `lg:hidden`, matching a rail that
      // docked from 1024; Unit 24 moved the rail to 1280, and leaving this at `lg`
      // would have left the whole 1024-1280 band with no route to the Ask panel at all
      // -- a feature removed by a layout change, which is the one thing a disappearing
      // rail must not do.
      className={buttonClass(
        "secondary",
        // `bg-surface` rather than the variant's `bg-transparent`. A floating control
        // needs an opaque background or the figures scrolling underneath read through
        // it -- rendering this found a holding's gain showing through the label. It is
        // the one place a variant's fill is overridden, and the reason is that section
        // 5's variants describe controls in the flow.
        "bg-surface fixed right-4 bottom-4 z-10 shadow-sm xl:hidden",
      )}
    >
      <ExpandIcon />
      {t("chat.heading")}
    </Link>
  );
}
