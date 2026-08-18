import type { Translate } from "../../lib/i18n";
import { RailIcon } from "./Icons";
import { PanelToggle } from "./PanelToggles";

/**
 * The wordmark **is** the control that shows and hides the nav rail.
 *
 * ## Why it moved out of the top-right cluster
 *
 * It used to sit on the right, beside the palette and language controls, on the reasoning
 * that a control which hides a panel cannot live inside the panel it hides -- true, and it
 * does not follow that it belongs on the opposite side of the screen from it. The rail is
 * the leftmost column; its control is now in the leftmost corner, directly above it. That
 * is the same rule `AskHeader` already applies to the Ask panel, where expand and collapse
 * are one component in the panel's own corner, and the reported symptom here was the one
 * that rule was written for: the button for the left sidebar was not on the left, so it did
 * not read as belonging to it.
 *
 * Merging it into the wordmark rather than adding a sixth icon beside it is also the
 * smaller top bar -- the brand was a `<span>` doing nothing, and this is one control where
 * there were two elements.
 *
 * ## Below 1024 it is plain text, because there is no rail to disclose
 *
 * `NavRail` is `lg:block`: section 7 gives the narrow bands a scope switcher inside the
 * content column instead, which `app/page.tsx` renders. A toggle there would write a
 * cookie and change nothing on screen, which is the same lie as a chooser with one option
 * -- the control asserts that a panel exists to be shown. So the button renders from `lg`
 * up and the brand renders as text below it. Both readings live in this one file, so the
 * next reader cannot add a third somewhere else.
 */
export function BrandToggle({ collapsed, t }: { collapsed: boolean; t: Translate }) {
  const title = t("app.title");
  return (
    <>
      <span className="mono text-sm font-semibold text-fg lg:hidden">{title}</span>
      <PanelToggle
        panel="rail"
        collapsed={collapsed}
        t={t}
        // `aria-label` replaces the content rather than adding to it, so naming only the
        // action would take the wordmark away from a screen reader entirely.
        label={t("brand.toggle", {
          title,
          action: t(collapsed ? "panel.show.rail" : "panel.hide.rail"),
        })}
        variant="secondary"
        className="mono pl-2"
      >
        <RailIcon />
        {title}
      </PanelToggle>
    </>
  );
}
