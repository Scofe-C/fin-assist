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
