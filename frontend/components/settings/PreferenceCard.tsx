import type { Translate } from "../../lib/i18n";
import { helpKey, labelKey, outcomeKey, tierKey } from "../../lib/settings-view";
import type { Preference, Saved } from "../../lib/settings-view";
import { Card } from "../primitives/Card";
import { PreferenceControl } from "./PreferenceControl";

/**
 * One preference: what it is, where its value came from, and how to change it.
 *
 * ## The provenance line is why this page exists
 *
 * Block 02 section 8's sentence is the sharpest in that document: an agent that says
 * "given your moderate risk tolerance" to somebody who never said it has
 * hallucinated, **and the hallucination came out of the database.** This is the one
 * surface where that distinction is visible to the person it is about.
 *
 * `attributable` is read from the wire and never recomputed from `tier`. The
 * classification is `domain/preferences.ATTRIBUTABLE`, and a second implementation
 * here would be a second thing that can be wrong about the one rule this card exists
 * to display. `lib/settings-view.ATTRIBUTABLE` mirrors it so a test can assert the
 * two agree -- not so this component can ask it.
 *
 * ## The distinction is structural, never hue
 *
 * `CLAUDE.md`: colour encodes one thing, the direction of money. A preference has no
 * direction, so a non-attributable value separates by **ink weight** and by carrying
 * one more sentence. That also keeps it legible with hue removed entirely, which is
 * the accessibility half of the same rule.
 *
 * And it is not an error state. Nothing is wrong when the assistant does not know
 * your risk tolerance -- it simply does not know, and says so. A dashed border or a
 * warning colour would read as a fault the reader has to repair.
 */
export function PreferenceCard({
  pref,
  saved,
  accountId,
  t,
}: {
  pref: Preference;
  saved: Saved | null;
  accountId: number | null;
  t: Translate;
}) {
  const outcome = saved !== null && saved.key === pref.key ? saved.outcome : null;
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-sm font-medium text-fg">{t(labelKey(pref.key))}</h2>
        <p className="text-sm text-fg-muted">{t(helpKey(pref.key))}</p>
      </div>

      <PreferenceControl pref={pref} accountId={accountId} t={t} />

      <div className="flex flex-col gap-1">
        <p
          className={
            "text-[11px] " + (pref.attributable ? "text-fg-muted" : "text-fg-subtle")
          }
        >
          {t(tierKey(pref.tier))}
        </p>
        {/*
          The user's own words, where there are any. Only a `chat` preference has
          them, and quoting is what makes that tier the strongest there is -- the
          model repeats what somebody said rather than a paraphrase of a paraphrase.
        */}
        {pref.evidence_quote === null ? null : (
          <blockquote className="border-l-2 border-border pl-2 text-[11px] text-fg-muted">
            {pref.evidence_quote}
          </blockquote>
        )}
      </div>

      {/*
        The outcome of the write that redirected here, on the card it was about.
        A page-level banner would make a reader match a sentence to a control, which
        is the work the redirect already did.
      */}
      {outcome === null ? null : (
        <p className="text-[11px] text-fg-muted" role="status">
          {t(outcomeKey(outcome))}
        </p>
      )}
    </Card>
  );
}
