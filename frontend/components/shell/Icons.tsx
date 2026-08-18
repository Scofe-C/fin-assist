/**
 * The handful of icons the shell needs, as inline SVG.
 *
 * No icon library. `lucide-react` is the obvious candidate and it is a dependency for
 * six glyphs, on an image already over its size budget, in a repository whose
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

/** The portfolio board. */
export function BoardIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M3 20.5h18" />
      <path d="M6 20.5V11M11 20.5V4.5M16 20.5v-6M21 20.5V8" />
    </Svg>
  );
}

/** The chat surface. */
export function ChatIcon(props: IconProps) {
  return (
    <Svg {...props}>
      <path d="M20.5 12.5a7.5 7.5 0 0 1-7.5 7.5H8l-4 3v-5.6A7.5 7.5 0 0 1 8 4.5h5a7.5 7.5 0 0 1 7.5 7.5Z" />
    </Svg>
  );
}
