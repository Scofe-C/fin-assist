/**
 * The four variants of brief section 5, and nothing else.
 *
 * 32px tall, 13px / weight 500, sentence case, 1px border, `--radius-control`.
 * Those numbers are shared by all four; only the border, fill and label colour
 * differ, which is why this is one component with a `variant` rather than four.
 *
 * **Focus is the only place interactive colour touches a button.** A 2px
 * `--fg-interactive` ring at 2px offset, and at rest nothing on the control
 * competes with the figures on the page -- which is the whole reason the palette
 * reserves hue for the direction of money.
 *
 * No `clsx`, no `cva`, no shadcn. There is no variant-composition dependency in
 * this project and the frontend image is already 285MB against a 200MB budget; a
 * lookup table of complete class strings is legible and costs nothing.
 */

import type { ButtonHTMLAttributes } from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";

const SHARED =
  "inline-flex h-8 items-center justify-center gap-1.5 rounded-control border px-3 " +
  "text-sm font-medium whitespace-nowrap " +
  "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-fg-interactive " +
  "disabled:cursor-not-allowed disabled:opacity-50";

const VARIANTS: Record<ButtonVariant, string> = {
  // At most one per view. The brief's rule, not enforceable here, but worth
  // reading beside the definition.
  primary: "border-fg bg-fg text-page hover:opacity-90",
  secondary: "border-control-edge bg-transparent text-fg hover:border-fg-muted",
  // Table row actions: no border at rest, one on hover. The absence is the point
  // -- a row of bordered buttons reads as more important than the data.
  ghost: "border-transparent bg-transparent text-fg-muted hover:border-control-edge hover:text-fg",
  // Irreversible actions only. The one sanctioned use of `--fg-down` outside a
  // money figure, and it is a border and a label rather than a fill, so it does
  // not read as a loss.
  danger: "border-fg-down bg-transparent text-fg-down hover:bg-fill-down",
};

/**
 * The classes for a variant, so a `<Link>` can look like a button without being one.
 *
 * Exported because navigation that acts as a control has to *read* as a control, and the
 * correct element for "go somewhere" is an anchor. Wrapping a `<Link>` in a `<button>`
 * would give a screen reader a button that is really a link, and styling the anchor by
 * hand would be a second copy of section 5's numbers -- which is how a border ends up on
 * three controls and missing from the fourth.
 *
 * This exists because that is exactly what happened. The top bar's links were bare text
 * and its toggles were `ghost`, on the reasoning that chrome must not outweigh the
 * figures. The brief does not say that: it says **all** buttons carry a 1px border, that
 * `secondary` is *the default*, and that `ghost` is for **table row actions**. The result
 * was a nav rail whose "board" link did not look pressable, so the way back from the
 * expanded Ask panel was present and invisible.
 */
export function buttonClass(variant: ButtonVariant = "secondary", extra = ""): string {
  return `${SHARED} ${VARIANTS[variant]} ${extra}`;
}

export function Button({
  variant = "secondary",
  className = "",
  type = "button",
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: ButtonVariant }) {
  return <button type={type} className={buttonClass(variant, className)} {...rest} />;
}
