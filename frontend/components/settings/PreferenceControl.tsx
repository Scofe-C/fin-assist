import { savePreference } from "../../app/actions";
import type { Translate } from "../../lib/i18n";
import { asChoice, asList, asNumber, asText, choiceKey, numberBounds } from "../../lib/settings-view";
import type { Preference } from "../../lib/settings-view";
import { Button } from "../primitives/Button";
import { SegmentedControl } from "../primitives/SegmentedControl";

/**
 * The four controls a preference can be edited with, and one `<form>` each.
 *
 * ## One form per card, not one per page
 *
 * `page-settings.md` section 1. Five keys in one submission means one invalid value
 * refuses four valid ones, and a page-level save button invites a reader to believe
 * the page holds unsaved state -- which it never should, because every control here
 * commits on activation.
 *
 * ## No client JavaScript
 *
 * Every control is a plain form posting to `savePreference`, the pattern
 * `app/actions.ts` established for the palette, the locale and the ack. The tag list
 * is the one that would be tempting as a client island and is deliberately not:
 * adding is an input plus a submit, removing is a submit per tag, and both work with
 * scripting off.
 *
 * ## `kind` travels in the post
 *
 * The action assembles the new value differently for each kind, and it cannot infer
 * which from the fields present -- an emptied textarea and an unfilled add box look
 * identical in `FormData`. So the kind is submitted, which is the same reason the
 * ack form submits `scope` rather than inferring it from a missing symbol.
 */
export function PreferenceControl({
  pref,
  accountId,
  t,
}: {
  pref: Preference;
  accountId: number | null;
  t: Translate;
}) {
  if (pref.kind === "choice") return <ChoiceControl pref={pref} accountId={accountId} t={t} />;
  if (pref.kind === "list") return <ListControl pref={pref} accountId={accountId} t={t} />;
  if (pref.kind === "number") return <NumberControl pref={pref} accountId={accountId} t={t} />;
  return <TextControl pref={pref} accountId={accountId} t={t} />;
}

/** The hidden fields every submission carries. */
function Carried({
  pref,
  accountId,
}: {
  pref: Preference;
  accountId: number | null;
}) {
  return (
    <>
      <input type="hidden" name="key" value={pref.key} />
      <input type="hidden" name="kind" value={pref.kind} />
      {/*
        The scope, for the same reason the ack form carries it: the action redirects
        back here, and losing `?account=` on the round trip would silently change what
        the rest of the application is about.
      */}
      {accountId === null ? null : (
        <input type="hidden" name="account" value={String(accountId)} />
      )}
    </>
  );
}

function ChoiceControl({
  pref,
  accountId,
  t,
}: {
  pref: Preference;
  accountId: number | null;
  t: Translate;
}) {
  const selected = asChoice(pref);
  return (
    <form action={savePreference}>
      <Carried pref={pref} accountId={accountId} />
      <SegmentedControl
        segments={pref.choices.map((choice) => ({
          value: choice,
          labelKey: choiceKey(pref.key, choice),
        }))}
        // A stored value outside its own vocabulary selects nothing rather than
        // selecting the first segment. It can only happen if a vocabulary shrank
        // while rows still hold the removed member, and a control that quietly
        // highlighted a neighbour would be asserting a choice nobody made.
        value={selected ?? ""}
        submitName="value"
        t={t}
        label={t(`settings.key.${pref.key}`)}
      />
    </form>
  );
}

function ListControl({
  pref,
  accountId,
  t,
}: {
  pref: Preference;
  accountId: number | null;
  t: Translate;
}) {
  const entries = asList(pref);
  return (
    <div className="flex flex-col gap-2">
      {entries.length === 0 ? (
        <p className="text-sm text-fg-muted">{t("settings.exclusions.empty")}</p>
      ) : (
        <ul className="flex flex-wrap gap-1.5">
          {entries.map((entry) => (
            <li key={entry}>
              {/*
                A form per tag, because a remove button has to say *which* tag and a
                shared form would need the value on the button -- which is exactly
                what this is, one level up. The list travels in `current` so the
                action can rebuild it; the backend normalises whatever arrives.
              */}
              <form action={savePreference} className="inline">
                <Carried pref={pref} accountId={accountId} />
                {entries.map((other) => (
                  <input key={other} type="hidden" name="current" value={other} />
                ))}
                <button
                  type="submit"
                  name="remove"
                  value={entry}
                  className={
                    "inline-flex h-[18px] items-center gap-1 rounded-chip border " +
                    "border-control-edge px-1.5 text-[11px] leading-none text-fg-muted " +
                    "hover:border-fg-muted hover:text-fg focus-visible:outline-2 " +
                    "focus-visible:outline-offset-2 focus-visible:outline-fg-interactive"
                  }
                  aria-label={t("settings.exclusions.remove", { entry })}
                >
                  <span>{entry}</span>
                  <span aria-hidden="true">x</span>
                </button>
              </form>
            </li>
          ))}
        </ul>
      )}
      <form action={savePreference} className="flex gap-2">
        <Carried pref={pref} accountId={accountId} />
        {entries.map((other) => (
          <input key={other} type="hidden" name="current" value={other} />
        ))}
        <input
          type="text"
          name="add"
          // From the wire, never a literal. `MAX_EXCLUSION_LENGTH` moving would
          // otherwise leave this field truncating at the old figure with nothing
          // said -- the same argument that puts `choices` on the response.
          maxLength={pref.max_length ?? undefined}
          placeholder={t("settings.exclusions.placeholder")}
          aria-label={t("settings.exclusions.placeholder")}
          className={
            "h-8 flex-1 rounded-control border border-control-edge bg-page px-2 text-sm " +
            "focus-visible:outline-2 focus-visible:outline-offset-2 " +
            "focus-visible:outline-fg-interactive"
          }
        />
        <Button type="submit" variant="secondary">
          {t("settings.exclusions.add")}
        </Button>
      </form>
    </div>
  );
}

/**
 * A whole number the reader types, with the unit beside it and the bounds on the input.
 *
 * The card this replaced was a `SegmentedControl` over conservative / moderate /
 * aggressive, and a reader asked the question that ended it: what is "moderate"?
 * Nothing could answer, because nothing computed from the word.
 *
 * `min` and `max` come off the wire and are not written here. `numberBounds` answers
 * for both or for neither, so an input cannot end up with a floor and no ceiling --
 * and a bound spelled in this file would keep refusing at the old figure for as long
 * as anybody looked at the browser instead of the server.
 *
 * The `min`/`max` attributes are a courtesy and never the check. A browser refuses to
 * submit an out-of-range number and a request built by hand does not, so
 * `domain/preferences._normalise_number` is the enforcer and this only spares the
 * ordinary reader a round trip.
 *
 * `step={1}` because the stored value is an integer: without it a browser offers
 * decimals its own validator accepts and the server then refuses, which reads as the
 * form being broken rather than as the field being whole-numbered.
 */
function NumberControl({
  pref,
  accountId,
  t,
}: {
  pref: Preference;
  accountId: number | null;
  t: Translate;
}) {
  const bounds = numberBounds(pref);
  return (
    <form action={savePreference} className="flex flex-wrap items-center gap-2">
      <Carried pref={pref} accountId={accountId} />
      <input
        type="number"
        name="value"
        step={1}
        min={bounds?.min}
        max={bounds?.max}
        // `?? ""` for the reason the textarea gives: an empty field is empty, and a
        // number put here as a hint would be saved as though somebody had typed it.
        defaultValue={asNumber(pref) ?? ""}
        aria-label={t(`settings.key.${pref.key}`)}
        className={
          "num h-8 w-20 rounded-control border border-control-edge bg-page px-2 text-sm " +
          "focus-visible:outline-2 focus-visible:outline-offset-2 " +
          "focus-visible:outline-fg-interactive"
        }
      />
      <span className="text-sm text-fg-muted">
        {t(`settings.unit.${pref.key}`, {
          min: String(bounds?.min ?? ""),
          max: String(bounds?.max ?? ""),
        })}
      </span>
      <Button type="submit" variant="secondary">
        {t("settings.save")}
      </Button>
    </form>
  );
}

function TextControl({
  pref,
  accountId,
  t,
}: {
  pref: Preference;
  accountId: number | null;
  t: Translate;
}) {
  return (
    <form action={savePreference} className="flex flex-col items-start gap-2">
      <Carried pref={pref} accountId={accountId} />
      <textarea
        name="value"
        rows={3}
        maxLength={pref.max_length ?? undefined}
        // `?? ""` and not `?? "none set"`. The stored value is null and the field is
        // empty; a placeholder saying so is copy, and copy in a value would be saved
        // as if somebody had typed it.
        defaultValue={asText(pref) ?? ""}
        placeholder={t("settings.goals.placeholder")}
        aria-label={t(`settings.key.${pref.key}`)}
        className={
          "w-full rounded-control border border-control-edge bg-page p-2 text-sm " +
          "focus-visible:outline-2 focus-visible:outline-offset-2 " +
          "focus-visible:outline-fg-interactive"
        }
      />
      <Button type="submit" variant="secondary">
        {t("settings.save")}
      </Button>
    </form>
  );
}
