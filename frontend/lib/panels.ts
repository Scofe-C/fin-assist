/**
 * Which of the two rails are collapsed, as a pure state machine over cookie values.
 *
 * FRONTEND_BRIEF.md section 7: "Both rails collapse independently and remember their
 * state." That was deferred once with the reasoning that a stored collapse is a third
 * preference cookie for a problem the viewport already answers -- which was wrong twice
 * over. The viewport answers "is there room", and a reader collapsing a panel is saying
 * "I do not want this right now", which is a different question with a different answer.
 * And a panel that cannot be put away is one a reader has to work around rather than with.
 *
 * Here rather than in a component or the server action for the reason `prefs.ts` is:
 * anything reading a cookie imports `next/headers`, and `vitest.config.ts` is node-only.
 * The interesting case is that **collapsed is the value and expanded is the default**, so
 * the absence of a cookie has to mean something -- and getting that backwards is a bug a
 * test catches and a glance does not.
 */

/** The two collapsible rails. The names are the cookie names and the form values. */
export const PANELS = ["rail", "chat"] as const;

export type Panel = (typeof PANELS)[number];

/** The form field a toggle submits its panel name under. */
export const PANEL_FIELD = "panel";

export function isPanel(value: unknown): value is Panel {
  return typeof value === "string" && (PANELS as readonly string[]).includes(value);
}

/** `panel-rail` / `panel-chat`. Prefixed so neither collides with `theme` or `locale`. */
export function panelCookie(panel: Panel): string {
  return `panel-${panel}`;
}

/**
 * The one value that means collapsed. Anything else, including absence, is expanded.
 *
 * Storing only the non-default state is the same choice `theme` makes, and for the same
 * reason: a reader who has never touched the control has expressed no preference, and the
 * absence of a cookie is the honest representation of that. It also means the default can
 * change without every stored cookie becoming a lie about what the reader chose.
 */
export const COLLAPSED = "collapsed";

export function isCollapsed(cookieValue: string | undefined): boolean {
  return cookieValue === COLLAPSED;
}

/**
 * What to write for a panel being toggled from its current state.
 *
 * `null` means delete the cookie -- expanding is the default, so it is stored as an
 * absence rather than as `"expanded"`. Same discipline as `themeChoice`, and the same
 * failure avoided: a third string would need a reader everywhere the cookie is consulted.
 */
export function toggled(current: string | undefined): typeof COLLAPSED | null {
  return isCollapsed(current) ? null : COLLAPSED;
}
