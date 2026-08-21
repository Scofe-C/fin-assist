/**
 * The handful of icons the shell needs, as inline SVG.
 *
 * No icon library. `lucide-react` is the obvious candidate and it is a dependency for
 * a handful of glyphs, on an image already over its size budget, in a repository whose
 * engineering boundaries name "no speculative abstraction" and list every dependency it
 * has refused. Six paths cost nothing to keep.
 *
 * ## They are decoration, and that is a deliberate accessibility choice
 *
 * Every icon here carries `aria-hidden` and no title. An icon is never the only thing
 * naming a control: each caller supplies real text, either visible or in an
 * `aria-label`. That is the rule the brief's section 10 implies and it is the one thing
 * an icon-only interface usually gets wrong -- an icon-only submit button with no
 * accessible name is a control a screen reader announces as "button".
 *
 * `currentColor` throughout, so a caller's text colour is the icon's colour and no icon
 * introduces a hue. Section 2's rule that colour encodes only the direction of money
 * applies to these as much as to a cell.
 *
 * Sized in `em` rather than `px` so an icon tracks the type size beside it.
 */

type IconProps = {
  /** Multiplier on the current font size. */
  size?: string;
  className?: string;
};

function Svg({
  size = "1em",
  className = "",
  children,
}: IconProps & { children: React.ReactNode }) {
  return (
    <svg
      aria-hidden="true"
      focusable="false"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
    >
      {children}
    </svg>
  );
}

/** Light mode. */
export function SunIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <circle cx="12" cy="12" r="4.2" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.2 5.2l1.4 1.4M17.4 17.4l1.4 1.4M18.8 5.2l-1.4 1.4M6.6 17.4l-1.4 1.4" />
    </Svg>
  );
}

/** Dark mode. */
export function MoonIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M20 14.4A8.4 8.4 0 1 1 9.6 4a6.9 6.9 0 0 0 10.4 10.4Z" />
    </Svg>
  );
}

/**
 * Follow the system.
 *
 * A display rather than a half-sun-half-moon, because this state is not "in between
 * light and dark" -- it is "whatever the machine says", and the machine is the thing to
 * draw. A split glyph reads as a third palette.
 */
export function MonitorIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="2.5" y="4" width="19" height="12.5" rx="1.5" />
      <path d="M8.5 20.5h7M12 16.5v4" />
    </Svg>
  );
}

/**
 * Grow the chat panel to the full page.
 *
 * Arrows out of a corner pair, and `CollapseIcon` is the same drawing reversed. Drawn as
 * mirror images on purpose: the two controls are inverses, and if the glyphs were merely
 * *different* the pairing would rest on the labels alone.
 */
export function ExpandIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M14.5 4.5h5v5M9.5 19.5h-5v-5" />
      <path d="M19.5 4.5 13 11M4.5 19.5 11 13" />
    </Svg>
  );
}

/** Shrink it back to the rail. `ExpandIcon` reversed. */
export function CollapseIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M13.5 10.5h5v-5M10.5 13.5h-5v5" />
      <path d="M18.5 5.5 12 12M5.5 18.5 12 12" />
    </Svg>
  );
}

/** The left rail, for the control that puts it away. A panel beside a wider one. */
export function RailIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="3" y="4" width="18" height="16" rx="1.5" />
      <path d="M9 4v16" />
    </Svg>
  );
}

/**
 * The portfolio overview: the KPI row over a block. Not a pie chart, because the page
 * deliberately does not have one -- `page-portfolio.md` asks for a composition **bar**, on
 * the grounds that a pie with a typical holding count is a worse bar chart.
 */
export function BoardIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <rect x="3" y="4" width="7" height="6" rx="1" />
      <rect x="14" y="4" width="7" height="6" rx="1" />
      <rect x="3" y="14" width="18" height="6" rx="1" />
    </Svg>
  );
}

/** The holdings list: rows of figures. */
export function RowsIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M4 7h16M4 12h16M4 17h16" />
      <path d="M15 7v10" />
    </Svg>
  );
}

/** The alerts page: a bell, which is the one thing this product's icon set can borrow. */
export function BellIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" />
      <path d="M13.7 21a2 2 0 0 1-3.4 0" />
    </Svg>
  );
}

/**
 * A filed document. `/reports` is an archive of them, so the glyph is a page with a
 * folded corner rather than a chart: what distinguishes this route from `/` is not
 * that it has figures, it is that the figures were written down and stopped moving.
 */
export function DocIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" />
      <path d="M9 13h6" />
      <path d="M9 17h4" />
    </Svg>
  );
}

/**
 * The chat panel. Returns after `NavGroup`'s removal orphaned it, now naming the panel
 * rather than a route -- which is what it should have named all along.
 */
export function ChatIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M20.5 12.5a7.5 7.5 0 0 1-7.5 7.5H8l-4 3v-5.6A7.5 7.5 0 0 1 8 4.5h5a7.5 7.5 0 0 1 7.5 7.5Z" />
    </Svg>
  );
}

/**
 * Settings. A slider rack rather than the usual cog: this page is a small number of
 * discrete choices, and a cog says "configuration" in a product where the other five
 * routes are all views of data.
 */
export function SlidersIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M4 7h10" />
      <path d="M18 7h2" />
      <path d="M4 17h6" />
      <path d="M14 17h6" />
      <circle cx="16" cy="7" r="2" />
      <circle cx="12" cy="17" r="2" />
    </Svg>
  );
}
