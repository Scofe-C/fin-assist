import { setTheme } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import { SYSTEM } from "../../lib/prefs";
import { THEME_FIELD, type Theme } from "../../lib/theme";
import { MonitorIcon, MoonIcon, SunIcon } from "./Icons";

/**
 * Light, dark, or follow the system -- one button each.
 *
 * ## Three buttons, not one cycling button, and the icons are why
 *
 * The previous control was a single button labelled with what a press would *do*
 * ("next: dark"), because a cycle has to tell you where it is going or it is a guess.
 * An icon reads the other way round: a sun says "you are in light mode", not "press for
 * light mode". Those two conventions conflict, and swapping text for an icon on a
 * cycling button would silently switch which one was in force -- the reader would have
 * to press it to find out.
 *
 * Three buttons dissolve the conflict rather than picking a side. Each icon names a
 * state, the current one is filled, and every state is one press away. It also retires
 * the cycle's whole reason for existing: `nextTheme`'s third stop was load-bearing
 * because "follow the system" was reachable only if the button offered it, and here it
 * is simply a button.
 *
 * ## Still no client JavaScript
 *
 * A `<form>` per group with a submit button per state, each carrying `name`/`value`, so
 * the choice arrives as `FormData` and the server renders the next paint already
 * correct. `SegmentedControl` is the primitive this resembles and it could not be used:
 * it takes an `onSelect` callback, which makes it a client component, and a palette that
 * needs hydration before it can change is a palette that flashes.
 *
 * ## The accessible name is text, never the icon
 *
 * Every icon here is `aria-hidden`, so each button carries an `aria-label` from the
 * catalogue and the group carries one too. An icon-only submit button with no accessible
 * name is announced as "button", which is the standard way an icon interface fails
 * section 10 -- and it fails silently, because it looks finished.
 *
 * `aria-pressed` rather than `aria-current`: these are toggle buttons in a group, not
 * navigation. `title` repeats the label so a pointer user gets it on hover.
 */
export function ThemeChoice({ theme, t }: { theme: Theme | null; t: Translate }) {
  // `null` is "follow the system" -- the absence of a cookie, which is why the value
  // submitted for it is a string this module owns and the stored theme type does not.
  const active = theme ?? SYSTEM;

  return (
    <form action={setTheme} className="contents">
      <div
        role="group"
        aria-label={t("prefs.theme.label")}
        className="inline-flex rounded-control border border-control-edge"
      >
        <Choice value="light" active={active === "light"} t={t}>
          <SunIcon />
        </Choice>
        <Choice value="dark" active={active === "dark"} t={t}>
          <MoonIcon />
        </Choice>
        <Choice value={SYSTEM} active={active === SYSTEM} t={t}>
          <MonitorIcon />
        </Choice>
      </div>
    </form>
  );
}

function Choice({
  value,
  active,
  t,
  children,
}: {
  value: string;
  active: boolean;
  t: Translate;
  children: React.ReactNode;
}) {
  const label = t(`prefs.theme.${value}`);
  return (
    <button
      type="submit"
      name={THEME_FIELD}
      value={value}
      aria-pressed={active}
      aria-label={label}
      title={label}
      className={
        // The same ink inversion the segmented control uses, so a reader who has learned
        // one control has learned this one. No hue: a palette choice is not money.
        "px-2 py-1 first:rounded-l-control last:rounded-r-control " +
        "focus-visible:outline-2 focus-visible:outline-offset-2 " +
        "focus-visible:outline-fg-interactive " +
        (active
          ? "bg-fg text-page"
          : "text-fg-muted hover:text-fg")
      }
    >
      {children}
    </button>
  );
}
