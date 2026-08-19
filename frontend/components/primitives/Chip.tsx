/**
 * A chip, which is not a button.
 *
 * Brief section 5: chips are `--radius-chip`, ~18px tall, 11px; buttons are
 * `--radius-control`, 32px, 13px. **Size and radius carry the distinction and
 * colour does not** -- so the two are still tellable apart with hue removed
 * entirely, which is the accessibility half of the same rule.
 *
 * `as` exists because a chip is sometimes a label and sometimes a control, and the
 * two must not look different: a suggested follow-up is pressable, a rule type is
 * not. Rendering a non-interactive chip as a `<button>` would give it a pointer and
 * a focus stop it has no use for.
 */

import type { ButtonHTMLAttributes, ReactNode } from "react";

const SHARED =
  "inline-flex h-[18px] items-center rounded-chip border border-border px-1.5 " +
  "text-[11px] leading-none whitespace-nowrap";

/**
 * Section 5's chip numbers for a chip that is a `<Link>`.
 *
 * Exported for the reason `buttonClass` is: a `<Link>` acting as a control must wear the
 * primitive's classes rather than hand-rolled ones, or section 5's height, radius and
 * boundary end up with a second home. `border-control-edge` rather than `border-border` for
 * the same reason `ChipButton` uses it -- 1.18:1 is a hairline and the boundary of something
 * pressable has to clear 3:1.
 *
 * `active` fills it the way a pressed segment is filled, so the selected one is legible with
 * hue removed: this control's job is to say which subject the figures above it describe, and
 * getting that wrong mislabels every number on the block.
 */
export function chipClass(active: boolean): string {
  return (
    `${SHARED} focus-visible:outline-2 focus-visible:outline-offset-2 ` +
    "focus-visible:outline-fg-interactive " +
    (active
      ? "border-fg bg-fg text-page"
      : "border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg")
  );
}

export function Chip({ children }: { children: ReactNode }) {
  return <span className={`${SHARED} text-fg-muted`}>{children}</span>;
}

export function ChipButton({
  children,
  className = "",
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      type={type}
      className={
        // `border-control-edge` overriding `SHARED`'s `border-border`, because this one is
        // pressable and the plain `Chip` is not. A chip is a label and may take the
        // hairline; the boundary of something you can click has to clear 3:1, which
        // `--border` does not at 1.18:1. Same token, two jobs -- see styles/tokens.css.
        `${SHARED} border-control-edge text-fg-muted hover:border-fg-muted hover:text-fg ` +
        "focus-visible:outline-2 focus-visible:outline-offset-2 " +
        `focus-visible:outline-fg-interactive ${className}`
      }
      {...rest}
    >
      {children}
    </button>
  );
}
