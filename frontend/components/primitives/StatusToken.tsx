/**
 * A status token: the closed set of brief section 6, and nothing outside it.
 *
 * Three rules the type signature enforces rather than documents:
 *
 * 1. **The set is closed.** `TokenKind` is a union, so adding a data state means
 *    adding a member here and a message key -- which is what the brief means by
 *    "adding a state means adding a token to the table first". A component cannot
 *    invent one in passing.
 * 2. **A token goes in the column whose value it replaces**, so this renders an
 *    inline `<span>` and has no idea what a table is. It cannot span cells because
 *    it has nothing to span with.
 * 3. **It is never a sentence.** The copy comes from the catalogue under one key
 *    per kind, and every one of those is two words or fewer. Explanation lives on
 *    hover and on the detail page.
 *
 * Text and not an icon, so a screen reader gets it for free. No hue: an
 * uncomputable figure is a structural absence, and hue is the direction of money.
 */

import type { Translate } from "../../lib/i18n";

export type TokenKind = "unavailable" | "no_price" | "no_fx_rate" | "age" | "closed";

const KEYS: Record<Exclude<TokenKind, "age">, string> = {
  unavailable: "token.unavailable",
  no_price: "token.no_price",
  no_fx_rate: "token.no_fx_rate",
  // Unit 43. The first member that is not about a **figure** being absent: an account is
  // closed, which is a state of the thing itself rather than of a number computed from it.
  // It goes here anyway rather than becoming a bare `<span className="token">` in the
  // account panel, because the rule this file exists to enforce is that a component cannot
  // invent a state in passing -- and a token rendered outside the closed set is exactly
  // that, whatever it happens to look like.
  closed: "token.closed",
};

export function StatusToken({
  kind,
  t,
  title,
  age,
}: {
  kind: TokenKind;
  t: Translate;
  /**
   * The backend's own diagnostic prose. English in a Chinese UI, deliberately, so
   * it lives in a `title` while the visible copy is translated -- the number
   * ("2847s old, past the 600s threshold for XNAS") is one hover away for whoever
   * wants it, and no page ever parses it.
   */
  title?: string;
  /** Required by `age`, ignored otherwise. Already formatted by `lib/money.ts`. */
  age?: string;
}) {
  const text = kind === "age" ? age : t(KEYS[kind]);
  return (
    <span className="token" title={title}>
      {text}
    </span>
  );
}
