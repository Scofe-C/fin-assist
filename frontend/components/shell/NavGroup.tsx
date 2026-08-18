import Link from "next/link";

import { buttonClass } from "../primitives/Button";
import type { Translate } from "../../lib/i18n";
import { BoardIcon, ChatIcon } from "./Icons";

/**
 * The two routes, as bordered controls, with the current one filled.
 *
 * ## Why this exists as its own component
 *
 * The nav appeared twice with two different treatments and neither read as a control: the
 * top bar had bare `<Link>`s styled `label hover:text-fg`, and the rail had borderless
 * muted rows. Section 5 says **all** buttons carry a 1px border, that `secondary` is the
 * default, and that `ghost` -- no border at rest -- is for table row actions. Neither of
 * those was even ghost.
 *
 * The consequence was a reported defect rather than a theoretical one: after expanding the
 * Ask panel to `/chat` there was no visible way back. There *was* a way back, in the rail,
 * and it did not look pressable. A control nobody can see is a control that does not
 * exist, which is the same failure this codebase keeps finding in its data states.
 *
 * ## It has to live below the layout
 *
 * Marking the current route needs to know which route is showing, and
 * `app/layout.tsx` cannot: a layout receives neither `searchParams` nor the pathname
 * without becoming a client component. `AppShell` already takes `active` for the rail, so
 * the nav goes where that knowledge is and the top bar keeps only what is genuinely
 * route-independent -- the title and the two display preferences.
 *
 * ## The filled state is one vocabulary across three controls
 *
 * Active is `border-fg bg-fg text-page`, which is what `ScopeSwitcher` and `ThemeChoice`
 * already do. A reader who has learned one of these has learned all three, and there is
 * no hue in any of them -- colour is the direction of money, and navigation is not money.
 * `aria-current="page"` is the real signal; the fill is the visual one.
 */
export function NavGroup({
  active,
  orientation,
  t,
}: {
  active: "board" | "chat";
  /**
   * `row` for the horizontal group narrow viewports get, `column` for the rail. Not a
   * media query inside the component: the rail and the fallback are two instances at two
   * breakpoints, and one of them is hidden at any given width.
   */
  orientation: "row" | "column";
  t: Translate;
}) {
  const stacked = orientation === "column";
  return (
    <nav
      aria-label={t("nav.label")}
      className={stacked ? "flex flex-col items-stretch gap-1" : "flex items-center gap-1"}
    >
      <NavItem href="/" active={active === "board"} label={t("nav.board")} stacked={stacked}>
        <BoardIcon />
      </NavItem>
      <NavItem href="/chat" active={active === "chat"} label={t("nav.chat")} stacked={stacked}>
        <ChatIcon />
      </NavItem>
    </nav>
  );
}

function NavItem({
  href,
  active,
  label,
  stacked,
  children,
}: {
  href: string;
  active: boolean;
  label: string;
  stacked: boolean;
  children: React.ReactNode;
}) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      // Not `aria-label`: the text is in the DOM and only *visually* hidden in the narrow
      // rail, so the accessible name never depends on the viewport. A label that changes
      // with the breakpoint is a second source of truth for the same string.
      title={label}
      className={buttonClass(
        active ? "primary" : "secondary",
        // `justify-start` in the rail so two items of different label length line up on
        // their icons rather than centring independently.
        stacked ? "w-full justify-start" : "",
      )}
    >
      {children}
      <span className={stacked ? "hidden xl:inline" : ""}>{label}</span>
    </Link>
  );
}
