import { togglePanel } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import { PANEL_FIELD, type Panel } from "../../lib/panels";
import { buttonClass } from "../primitives/Button";
import { ChatIcon, RailIcon } from "./Icons";

/**
 * Put either rail away, or bring it back. Section 7's independent collapse.
 *
 * ## Why they live in the top bar
 *
 * A control that hides a panel cannot live inside the panel it hides -- collapsing it
 * would take the control with it, and there would be nothing left to press. So the pair
 * sits in the top bar beside the language and palette controls, which is the row that is
 * present at every width and on every route.
 *
 * That is also what makes a fully collapsed rail legible: what remains of the chat panel
 * when it is put away is exactly one button, in a fixed place, with `aria-expanded` saying
 * which state it is in. The panel does not shrink to a sliver or leave a stub behind.
 *
 * ## Still a form, still no client JavaScript
 *
 * One `<form>` per toggle posting to `togglePanel`, with the panel name as the submit
 * button's `value`. The next paint arrives already collapsed, which a client toggle could
 * not do without either a layout shift or a blocking script.
 *
 * `aria-expanded` rather than `aria-pressed`: these disclose a region rather than latch a
 * setting, and the distinction is what a screen reader announces.
 */
export function PanelToggles({
  collapsed,
  t,
}: {
  collapsed: Record<Panel, boolean>;
  t: Translate;
}) {
  return (
    <>
      <Toggle panel="rail" collapsed={collapsed.rail} t={t}>
        <RailIcon />
      </Toggle>
      <Toggle panel="chat" collapsed={collapsed.chat} t={t}>
        <ChatIcon />
      </Toggle>
    </>
  );
}

function Toggle({
  panel,
  collapsed,
  t,
  children,
}: {
  panel: Panel;
  collapsed: boolean;
  t: Translate;
  children: React.ReactNode;
}) {
  // The label names what a press will *do*, which is the right convention for a control
  // whose two states are "showing" and "hidden" -- unlike the palette, where each icon
  // names a state it can be in. `aria-expanded` carries the current state instead, so the
  // two facts are both available and neither is inferred from the other.
  const label = t(collapsed ? `panel.show.${panel}` : `panel.hide.${panel}`);
  return (
    <form action={togglePanel} className="contents">
      <button
        type="submit"
        name={PANEL_FIELD}
        value={panel}
        aria-expanded={!collapsed}
        aria-label={label}
        title={label}
        className={buttonClass(collapsed ? "secondary" : "primary", "w-8 px-0")}
      >
        {children}
      </button>
    </form>
  );
}
