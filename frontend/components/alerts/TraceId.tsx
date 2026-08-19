"use client";

import { useState } from "react";

import { type Messages, makeTranslate } from "../../lib/i18n";

/**
 * The trace id, copyable in one action. Criterion 7.
 *
 * `page-alerts.md` calls this "the single most useful thing on this page for a self-hosting
 * user", and it is right: one `X-Trace-Id` greps out the whole chain across six processes,
 * from the tick that moved the state to the mail that reported it. `alert_event.trace_id` is
 * NOT NULL for exactly that reason.
 *
 * ## Why the whole thing is the button
 *
 * "One action" is the requirement, and a separate copy icon beside the text is two targets
 * where one would do -- and on a 32-character hex string the icon is the smaller of them. So
 * the id **is** the control: 11px mono, as the spec asks.
 *
 * ## And why it is deliberately not a section-5 button
 *
 * It wore `buttonClass("ghost")` for one build, on the rule that a control should not carry a
 * second hand-rolled copy of section 5's numbers. That rule is about controls section 5
 * describes, and this is not one: those are 32px tall with a 13px sentence-case label, and this
 * is an 11px monospace identifier -- so every one of the numbers was already being overridden,
 * which is the tell.
 *
 * What made it a defect rather than a smell is `whitespace-nowrap`, which `buttonClass` puts in
 * its shared classes. Measured with `scripts/measure_layout.py --fit "ol li p" --nowrap`, this
 * line needs **299px** on one line; at a 360px viewport the panel's container is 328px and the
 * timeline's own `pl-3` takes more, so it overflowed by 10px with `overflow-x: visible` -- a
 * trace id partly off-screen and unreachable, which is the worse half of that tool's remit.
 *
 * `break-all` rather than `break-words`: a hex string has no word boundaries, so the only place
 * to break it is between two characters. Breaking it costs nothing, because the copy takes the
 * id from props and never from the rendered text -- so what a reader pastes is whole however
 * the line wrapped.
 *
 * ## Why it degrades rather than failing
 *
 * `navigator.clipboard` needs a secure context, and this product is served over plain HTTP
 * on a LAN by design. So the id is **always selectable text**: with no JavaScript, or on
 * `http://192.168.x.x`, a reader can still select and copy it by hand. The button is an
 * enhancement over something that already works, which is the only honest shape for a
 * feature that cannot be guaranteed.
 *
 * A failed copy says nothing rather than claiming success. Flashing "Copied" over a
 * clipboard that did not receive anything is the same class of lie as a patched number
 * passing verification -- and here the reader would discover it only after pasting into a
 * terminal and getting the wrong chain.
 */
export function TraceId({ traceId, messages }: { traceId: string; messages: Messages }) {
  const t = makeTranslate(messages);
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(traceId);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // Insecure context, or permission refused. The text is still selectable, so the
      // reader has a way through; asserting otherwise would be worse than saying nothing.
      setCopied(false);
    }
  }

  return (
    <span className="inline-flex items-center gap-2">
      <span className="label">{t("alerts.trace.label")}</span>
      <button
        type="button"
        onClick={copy}
        title={t("alerts.trace.copy")}
        aria-label={t("alerts.trace.copy")}
        className={
          // The focus ring is copied from `buttonClass`'s shared classes on purpose: it is
          // the one part of section 5 that does apply, because a control a keyboard can reach
          // has to show that it has been reached.
          "mono rounded-control border border-transparent px-1.5 text-left text-[11px] " +
          "tracking-wide break-all select-text text-fg-muted hover:border-control-edge " +
          "hover:text-fg focus-visible:outline-2 focus-visible:outline-offset-2 " +
          "focus-visible:outline-fg-interactive"
        }
      >
        {traceId}
      </button>
      {/* `aria-live` so the confirmation is announced rather than only seen -- the action
          has no other visible result, so a reader who cannot see the flash has no way to
          tell whether the press did anything. */}
      <span aria-live="polite" className="label">
        {copied ? t("alerts.trace.copied") : ""}
      </span>
    </span>
  );
}
