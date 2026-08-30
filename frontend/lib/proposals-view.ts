import type { components } from "./api-types";

/**
 * Every decision a proposal card makes, on either of the two surfaces it appears on.
 *
 * The same card sits at the top of `/settings` and at the end of a report -- **two
 * positions for one record** -- so the decisions live here rather than in
 * `settings-view.ts`: two consumers from the first commit, and `vitest.config.ts` is
 * node-only.
 *
 * ## Two closed sets, mirrored by hand, again
 *
 * `openapi.json` types both `outcome` fields as bare `string`, because each comes from
 * a `TypedDict` whose field is `str` and a Python `Final` tuple does not survive into a
 * JSON Schema. `tests/proposals-view.test.ts` pins them against **both** message
 * catalogues, exactly as `settings-view` and `reports-view` pin theirs: a token with no
 * phrase renders as itself, which reads as deliberate rather than as a gap.
 */

export type Proposal = components["schemas"]["ProposalOut"];
export type DecisionResult = components["schemas"]["ProposalDecisionOut"];

/** `domain/preferences.DECISION_OUTCOMES`, mirrored. */
export const DECISION_OUTCOMES = [
  "accepted",
  "declined",
  "not_found",
  "stale",
  "already_decided",
] as const;

/**
 * `domain/preferences.STRENGTHS`, mirrored.
 *
 * Two members and it still earns a set, because the card's whole first sentence is
 * decided by it: `stated` quotes something the user said and asks whether to keep it,
 * `inferred` says the assistant concluded it and asks whether that was right. Reading
 * an unknown third as either would put a claim about evidence on the reader's screen
 * that nothing in this build supports.
 */
export const STRENGTHS = ["stated", "inferred"] as const;

export type Strength = (typeof STRENGTHS)[number];

/**
 * The token the decision action writes when the API never answered.
 *
 * The same shape and the same argument as `settings-view.UNREACHABLE`, and a separate
 * constant rather than an import because these are two vocabularies that happen to
 * agree: a card's outcomes and a form write's outcomes are different closed sets, and
 * sharing the sentinel between them would be the one place they are coupled.
 */
export const UNREACHABLE = "unreachable";

/**
 * The sentence for a decision's outcome.
 *
 * `not_found` and `stale` are not errors and their copy must not read like one.
 * A report opened three weeks after it was written carries a card whose proposal may
 * have been answered on `/settings` since (`not_found`), or whose key may have been
 * set from the form since (`stale`) -- both are the ordinary consequence of section
 * 3.3 putting one record in two places, and both are things the reader did.
 */
export function decisionOutcomeKey(outcome: string): string {
  if (outcome === UNREACHABLE) return "proposals.outcome.unreachable";
  return (DECISION_OUTCOMES as readonly string[]).includes(outcome)
    ? `proposals.outcome.${outcome}`
    : "proposals.outcome.unrecognised";
}

/**
 * Which question the card asks, from the evidence strength.
 *
 * Block 07 section 3.1 fixes the wording difference and gives the reason: "the model
 * judged that the user said this" can itself be wrong, so both go to a card -- but one
 * of them is quoting and the other is guessing, and a card that asked the same question
 * for both would be claiming the guess was a quote.
 */
export function strengthKey(strength: string): string {
  return (STRENGTHS as readonly string[]).includes(strength)
    ? `proposals.ask.${strength}`
    : "proposals.ask.unknown";
}

/**
 * What the card shows as the value that would be stored.
 *
 * `value` is `string | number | string[] | null`, because one endpoint serves four
 * shapes of preference -- the same union `settings-view.asList` exists for. A list is
 * joined rather than rendered as tags: this is a sentence about what would change, not
 * the editor, and the editor is one card away on the same page.
 *
 * A number goes through `String` and carries **no unit**, deliberately. The unit is
 * copy and lives in the catalogue, and a proposal card is a sentence built from a
 * message key -- pasting "%" on here would put it in one of the two sentences and not
 * the other. `String` and not a formatter: `lib/money.ts` is where a figure gets
 * written, and a whole percent is not one of the figures it is written for.
 *
 * `null` is possible on the wire and is not possible in a proposal -- a marker that
 * proposed nothing is refused by the grammar -- so it renders as the empty string and
 * the caller shows the key's own label instead of a blank quotation.
 */
export function valueText(value: string | number | string[] | null): string {
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "number") return String(value);
  return value ?? "";
}

/**
 * Whether the proposal would add to a list rather than replace a value.
 *
 * The card says "add X to your exclusions" or "set your risk tolerance to X", and the
 * difference is not cosmetic: the first leaves four existing entries alone and the
 * second replaces what is there. A reader approving the wrong one of those has been
 * misled by the sentence rather than by the write.
 *
 * Derived from the two values rather than sent: `current_value` being a list is what
 * makes this an append, and the API deliberately does not carry the operator -- the
 * merged value is already what would be stored.
 */
export function isAddition(proposal: Proposal): boolean {
  return Array.isArray(proposal.value) && Array.isArray(proposal.current_value);
}

/**
 * The entries an addition would actually add.
 *
 * `value` is the **merged** list -- what would be stored -- and rendering that after
 * the word "add" is how a card comes to say *"add Defense, tobacco, coal to your
 * exclusions"* when two of the three are already there. Found by looking at the page,
 * which is the only place it is visible: every value on the wire was correct.
 *
 * Compared case-insensitively because `domain/preferences.normalise` deduplicates that
 * way and keeps the first spelling, so a merged list can hold `Defense` where the
 * proposal said `defense`. A comparison that missed that would call an entry new and
 * print it beside the one it matched.
 *
 * Empty is possible only if the merge changed nothing, which `store.propose` answers
 * `no_change` to before a row exists -- so the caller falls back to the whole list
 * rather than rendering "add nothing".
 */
export function addedItems(proposal: Proposal): string[] {
  if (!Array.isArray(proposal.value)) return [];
  const before = Array.isArray(proposal.current_value)
    ? proposal.current_value.map((entry) => entry.toLowerCase())
    : [];
  return proposal.value.filter((entry) => !before.includes(entry.toLowerCase()));
}

export type Decided = { id: string; outcome: string; key: string | null };

/**
 * The outcome of the decision that redirected here, from the query string.
 *
 * Both halves are required, for the reason `settings-view.savedFrom` gives: an
 * `?outcome=` naming no card describes nothing, and an id with no outcome would have
 * to mean "it worked", which is an absence carrying a value.
 *
 * The id stays a **string** and is never parsed, which is `board.scopeFromParam`'s
 * argument rather than a workaround for the banned globals: this is an opaque
 * identifier that happens to be written in digits, nothing arithmetic ever happens to
 * it, and the only question asked of it is whether it is the card in front of us. The
 * digits check is a `RegExp` so a hand-edited address bar cannot match a card on
 * `"7 "`.
 */
export function decidedFrom(
  params: Record<string, string | string[] | undefined>,
): Decided | null {
  const one = (name: string): string | null => {
    const value = params[name];
    return typeof value === "string" && value.length > 0 ? value : null;
  };
  const raw = one("decided");
  const outcome = one("outcome");
  if (raw === null || outcome === null) return null;
  return /^[0-9]+$/.test(raw) ? { id: raw, outcome, key: one("key") } : null;
}

/** Whether the outcome in the URL is about this card. */
export function decidedIs(decided: Decided | null, id: number): boolean {
  return decided !== null && decided.id === String(id);
}

/**
 * The outcome of a decision whose card is no longer on the page, or `null`.
 *
 * Every answer removes the card it was about -- accepting and declining both take the
 * row out of `status='proposed'`, and the read that follows the redirect returns one
 * fewer proposal. So the sentence saying what happened has nowhere to render, and the
 * page that just took a write from somebody shows them nothing at all.
 *
 * Found by pressing the button and reading the page: `accepted` produced a visible
 * effect one card down (the tier line moved to `chat_stated`) and `declined` produced
 * **no visible change whatever**. "Did that work" is not a question a reader should
 * have to answer by inspecting a provenance line.
 *
 * ## It must name a preference the page is actually showing
 *
 * The outcome travels in the query string, so what is being rendered is whatever the
 * address bar says -- and the first version of this rendered *"Saved. The assistant may
 * now describe it as yours."* for `?decided=999999&outcome=accepted`, a confirmation of
 * something that never happened, reachable by a link.
 *
 * So the decision carries the `key` it was about, and the sentence renders only when
 * that key is one the page has just read from the API. That is exactly the bound
 * `settings-view.savedFrom` already has -- its sentence renders on the card it names --
 * and it leaves the same residue: a hand-edited URL naming a real key still produces a
 * sentence. What it removes is the unbounded case, where nothing at all had to exist.
 *
 * `not_found` is the one outcome that carries no key, because there was no row. It is
 * also the one whose sentence is true of a made-up id -- "this one has already been
 * answered somewhere else" -- so it is allowed through without one.
 *
 * A card still on the page keeps its own sentence: `stale` and `already_decided` happen
 * while it stands, so this returns null and one outcome never reads as two events.
 */
export function orphanOutcome(
  decided: Decided | null,
  proposals: readonly Proposal[],
  known: readonly string[],
): string | null {
  if (decided === null) return null;
  if (proposals.some((proposal) => decidedIs(decided, proposal.id))) return null;
  if (decided.key === null) return decided.outcome === "not_found" ? decided.outcome : null;
  return known.includes(decided.key) ? decided.outcome : null;
}
