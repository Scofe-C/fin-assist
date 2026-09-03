import { saveEmail } from "../../app/actions";
import { contactOutcomeKey, wroteAddress } from "../../lib/contact-view";
import type { Contact } from "../../lib/contact-view";
import type { Translate } from "../../lib/i18n";
import { Button } from "../primitives/Button";
import { Card } from "../primitives/Card";

/**
 * Where notifications are sent, and the one field that changes it.
 *
 * ## Its own card in its own panel, deliberately not a sixth preference card
 *
 * The five cards below it each carry a tier -- a sentence about how much evidence there
 * is that the reader meant it -- because a preference can be inferred from a
 * conversation. An address cannot be inferred, has no tier, and never reaches a prompt.
 * Rendered in that row it would inherit the question "how do you know I said this",
 * which has no answer here, and the absence of a tier line would read as a card whose
 * provenance failed to load.
 *
 * ## The address was already being used; it just could not be seen or changed
 *
 * `app_user.email` has been migration 012's `dev@localhost` since it was written, and
 * every alert and report mail has been addressed to it. So the field is not new
 * behaviour, it is the first sight of behaviour that was already there -- which is why
 * the card shows the stored address even before anybody edits it.
 *
 * ## No client JavaScript
 *
 * A plain `<form>` posting to `saveEmail`, the pattern every control on this page
 * follows. `type="email"` is the browser's own hint and nothing more: it gets the right
 * keyboard on a phone, and `domain/contact.check_email` remains the only thing that
 * decides what may be stored. `noValidate` is deliberately **not** set -- the browser's
 * refusal is a helpful first pass, and the server's is the one that counts.
 */
export function ContactCard({
  contact,
  outcome,
  accountId,
  t,
}: {
  /** The stored address, or `null` when the read failed. */
  contact: Contact | null;
  outcome: string | null;
  accountId: number | null;
  t: Translate;
}) {
  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-sm font-medium text-fg">{t("settings.contact.title")}</h2>
        <p className="text-sm text-fg-muted">{t("settings.contact.help")}</p>
      </div>

      {contact === null ? (
        // An unreachable read is not "there is no address". Drawing an empty box would
        // invite somebody to type theirs into a form whose save is equally unlikely to
        // land, and a blank field reads as a setting that was never configured.
        <p className="text-sm text-fg-muted">{t("settings.contact.unreachable")}</p>
      ) : (
        <form action={saveEmail} className="flex flex-wrap items-end gap-3">
          {accountId === null ? null : (
            <input type="hidden" name="account" value={String(accountId)} />
          )}
          <div className="flex min-w-64 flex-1 flex-col gap-1">
            <label className="label" htmlFor="email">
              {t("settings.contact.field")}
            </label>
            <input
              id="email"
              type="email"
              name="email"
              required
              defaultValue={contact.email}
              className={
                "h-8 rounded-control border border-control-edge bg-page px-2 text-sm " +
                "focus-visible:outline-2 focus-visible:outline-offset-2 " +
                "focus-visible:outline-fg-interactive"
              }
            />
          </div>
          <Button type="submit" variant="secondary">
            {t("settings.contact.submit")}
          </Button>
        </form>
      )}

      {/*
        What happened, in the card the form is in -- unlike a transaction, where a
        successful write closes the form and the sentence needs somewhere else to live.
        Nothing closes here, so the answer belongs beside the field it is about.

        Structural, never hue: on these pages the red/green pair means gain and loss, so
        a write that landed and one that was refused differ by ink weight and by the
        words. `wroteAddress` answers false for `unchanged`, which is a success that
        changed nothing -- and saying "saved" for it would describe an event that did
        not happen.
      */}
      {outcome === null ? null : (
        <p
          className={
            "border-l-2 py-1 pl-3 text-sm " +
            (wroteAddress(outcome)
              ? "border-fg-muted text-fg"
              : "border-fg-stale text-fg-muted")
          }
          role="status"
        >
          {t(contactOutcomeKey(outcome))}
        </p>
      )}
    </Card>
  );
}
