import Link from "next/link";

import { type Account, scopeHref, scopeName } from "../../lib/board";
import type { Translate } from "../../lib/i18n";
import { buttonClass } from "../primitives/Button";
import { CollapseIcon, ExpandIcon } from "./Icons";

/**
 * The Ask panel's header, in both of its widths, with the control that switches between
 * them.
 *
 * ## Why expand and collapse are one component
 *
 * `/chat` is not a page beside the board. `page-ask.md` says outright that the rail and
 * `/chat` are one component at two widths, so `/chat` is the Ask panel **expanded** -- and
 * a control that expands something belongs where the something is.
 *
 * The first version got that wrong twice over. `/chat` was a nav item in the left rail,
 * as though it were a peer of the board, while the panel it opens sits on the right; and
 * the way back was a `board` link, also on the left. So the pair of controls that grow and
 * shrink one panel lived on the opposite side of the screen from it, under two different
 * names, and neither read as the inverse of the other. The report was that there was no way
 * to undo the expansion.
 *
 * Rendering both states from one component is what makes the pairing structural rather
 * than a convention: the button occupies the same corner of the same header at both widths,
 * so collapsing is visibly the thing that undoes expanding.
 *
 * ## The scope travels with it
 *
 * Both directions go through `scopeHref`, so expanding under one account and collapsing
 * again returns to that account rather than to the combined view. Losing the scope on the
 * round trip would be a silent change of what the figures are about.
 */
export function AskHeader({
  mode,
  scope,
  accounts,
  t,
}: {
  /** `rail` is the docked panel, `expanded` is `/chat`. */
  mode: "rail" | "expanded";
  scope: number | null;
  accounts: readonly Account[];
  t: Translate;
}) {
  const expanded = mode === "expanded";
  const name = scopeName(scope, accounts);

  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-sm font-medium text-fg">{t("ask.label")}</h2>
        <Link
          // Expanded goes back to the board; docked goes to the expanded panel. Same
          // corner either way, which is the point.
          href={expanded ? scopeHref("/", scope) : scopeHref("/chat", scope)}
          className={buttonClass("secondary", "h-7 gap-1 px-2 text-xs")}
        >
          {expanded ? <CollapseIcon /> : <ExpandIcon />}
          {t(expanded ? "ask.collapse" : "ask.expand")}
        </Link>
      </div>

      {name === null ? null : (
        <p className="label">
          {/* Two facts in one line, and the second is what keeps the first from lying:
              `POST /v1/chat` carries no scope yet, so answers are not actually scoped. */}
          {t("ask.scope.viewing", { name })} {t("ask.scope.all_accounts")}
        </p>
      )}
    </div>
  );
}
