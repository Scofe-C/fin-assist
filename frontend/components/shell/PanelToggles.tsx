import { togglePanel } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import { PANEL_FIELD, type Panel } from "../../lib/panels";
import { buttonClass, type ButtonVariant } from "../primitives/Button";

/**
 * One control that puts a rail away, or brings it back. Section 7's independent collapse.
 *
 * ## Why this is one exported component rather than a pair
 *
 * It used to render both toggles side by side in the top-right cluster, on the reasoning
 * that a control which hides a panel cannot live inside the panel it hides -- which is
 * true, and does not imply that both belong in the same corner. The nav rail's toggle is
 * now the wordmark, in the leftmost corner directly above the rail it discloses; see
 * `BrandToggle`, which renders through this component so there is still exactly one place
 * that knows how a panel toggle is built. This one stays beside the palette and language
 * controls and discloses the Ask rail on the right.
 *
 * What makes a fully collapsed rail legible is unchanged: what remains of a panel that has
 * been put away is exactly one button, in a fixed place, with `aria-expanded` saying which
 * state it is in. The panel does not shrink to a sliver or leave a stub behind.
 *
 * ## Still a form, still no client JavaScript
 *
 * One `<form>` posting to `togglePanel`, with the panel name as the submit button's
 * `value`. The next paint arrives already collapsed, which a client toggle could not do
 * without either a layout shift or a blocking script.
 *
 * `aria-expanded` rather than `aria-pressed`: these disclose a region rather than latch a
 * setting, and the distinction is what a screen reader announces.
 *
 * `wrapperClass` exists because both toggles are hidden below 1024, where neither rail can
 * dock: `NavRail` and the Ask `<aside>` are both `lg:block`, so a press there would write a
 * cookie and change nothing on screen. It is on the wrapper rather than on the button
 * because `hidden` and the `inline-flex` inside `buttonClass` set the same property, and
 * which of the two wins depends on their order in the generated stylesheet.
 */
export function PanelToggle({
  panel,
  collapsed,
  t,
  label,
  variant,
  className = "w-8 px-0",
  wrapperClass = "hidden lg:contents",
  children,
}: {
  panel: Panel;
  collapsed: boolean;
  t: Translate;
  /** Overrides the accessible name, for a toggle whose visible content is not an icon. */
  label?: string;
  /**
   * Overrides the fill. By default a showing panel's toggle is `primary`, which is how an
   * icon with no label says which state it is in. A toggle carrying visible text does not
   * need that and must not take it: section 5 allows one `primary` per view, and the
   * wordmark is the wrong element to spend it on.
   */
  variant?: ButtonVariant;
  className?: string;
  wrapperClass?: string;
  children: React.ReactNode;
}) {
  // The label names what a press will *do*, which is the right convention for a control
  // whose two states are "showing" and "hidden" -- unlike the palette, where each icon
  // names a state it can be in. `aria-expanded` carries the current state instead, so the
  // two facts are both available and neither is inferred from the other.
  const name = label ?? t(collapsed ? `panel.show.${panel}` : `panel.hide.${panel}`);
  return (
    <form action={togglePanel} className={wrapperClass}>
      <button
        type="submit"
        name={PANEL_FIELD}
        value={panel}
        aria-expanded={!collapsed}
        aria-label={name}
        title={name}
        className={buttonClass(variant ?? (collapsed ? "secondary" : "primary"), className)}
      >
        {children}
      </button>
    </form>
  );
}
