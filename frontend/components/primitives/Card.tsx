/**
 * A card: `--radius-card`, a hairline border, a surface fill.
 *
 * Beside `components/ui/Panel.tsx` rather than replacing it, and the difference is
 * not cosmetic. A `Panel` is a section of a page -- a titled region with a rule
 * under the heading and no radius, because a data table wants square corners and a
 * decimal column wants to reach the edge. A `Card` is one figure or one answer,
 * standing alone, and the radius is what says so.
 *
 * Using a Card for a table would give the first and last rows rounded corners and
 * the rest square ones, which is why the two are separate rather than one component
 * with a flag.
 *
 * `dashed` is the brief's conditional-KPI treatment: a figure that could not be
 * produced keeps its card and takes a dashed border. It does not grey out and it
 * does not disappear -- a missing card reads as a feature that does not exist
 * rather than a number that could not be computed.
 */

import type { ReactNode } from "react";

export function Card({
  children,
  dashed = false,
  className = "",
}: {
  children: ReactNode;
  dashed?: boolean;
  className?: string;
}) {
  return (
    <div
      className={
        "rounded-card border bg-surface p-3 " +
        (dashed ? "border-dashed border-fg-stale " : "border-border ") +
        className
      }
    >
      {children}
    </div>
  );
}
