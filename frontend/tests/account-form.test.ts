import fs from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import {
  CLOSED_PARAM,
  CLOSED_ROW_KEY,
  CREATED_PARAM,
  CREATE_OUTCOMES,
  DEACTIVATE_OUTCOMES,
  UNREACHABLE,
  canClose,
  closeOutcomeKey,
  closedAccount,
  createOutcomeKey,
  createdAccount,
  kindKey,
  type AccountRow,
} from "../lib/account-form";
import { ADD_FORMS, ADD_PARAM, KIND_PARAM, panelTitleKey } from "../lib/txn-form";

const catalogue = (locale: string): Record<string, string> =>
  JSON.parse(fs.readFileSync(path.join(__dirname, "..", "messages", `${locale}.json`), "utf8"));

const row = (over: Partial<AccountRow> = {}): AccountRow => ({
  account_id: 1,
  name: "Main brokerage",
  kind: "brokerage",
  base_currency: "USD",
  is_active: true,
  ...over,
});

describe("the two outcome sets", () => {
  it("are the five and the four the service reports", () => {
    // Mirrored by hand because `openapi.json` types `outcome` as a bare `string` -- it
    // comes from a `TypedDict` whose field is `str`, and a Python tuple does not survive
    // into JSON Schema. Counted, or a member dropped in a refactor is invisible here.
    expect(CREATE_OUTCOMES.length).toBe(5);
    expect(DEACTIVATE_OUTCOMES.length).toBe(4);
    expect(new Set(CREATE_OUTCOMES).size).toBe(5);
    expect(new Set(DEACTIVATE_OUTCOMES).size).toBe(4);
  });

  it("share nothing, because creating and closing are two actions", () => {
    // `already_exists` belongs to one and `already_inactive` to the other, and neither
    // action can produce the other's answer. A shared set would make the page pick
    // between two sentences for one token -- the split the preference work made three
    // ways over one `outcome` string.
    const shared = CREATE_OUTCOMES.filter((outcome) =>
      (DEACTIVATE_OUTCOMES as readonly string[]).includes(outcome),
    );
    expect(shared).toEqual([]);
  });

  it("keep the transport failure out of both", () => {
    // The API refusing a name is an answer; the API not answering is not, and only one of
    // the two tells a reader whether anything changed.
    expect(CREATE_OUTCOMES).not.toContain(UNREACHABLE);
    expect(DEACTIVATE_OUTCOMES).not.toContain(UNREACHABLE);
  });

  it("gives every outcome in each set its own key, in its own namespace", () => {
    const created = CREATE_OUTCOMES.map(createOutcomeKey);
    const closed = DEACTIVATE_OUTCOMES.map(closeOutcomeKey);
    expect(new Set(created).size).toBe(CREATE_OUTCOMES.length);
    expect(new Set(closed).size).toBe(DEACTIVATE_OUTCOMES.length);
    // And the namespaces do not collide, so `unreachable` has two sentences -- one about
    // a create being safe to retry because the name is the identity, and one about a
    // closure being safe to retry because closing twice is an answer.
    expect(createOutcomeKey(UNREACHABLE)).not.toBe(closeOutcomeKey(UNREACHABLE));
  });

  it("falls back rather than rendering an unrecognised token on the page", () => {
    expect(createOutcomeKey("invented_last_week")).toBe(`account.create.outcome.${UNREACHABLE}`);
    expect(closeOutcomeKey("invented_last_week")).toBe(`account.close.outcome.${UNREACHABLE}`);
  });
});

describe("createdAccount and closedAccount", () => {
  it("are true for exactly one member each", () => {
    // `already_exists` answers false: nothing was written, and a page claiming otherwise
    // would tell somebody they had two accounts. `already_inactive` likewise -- the state
    // is right and this press did not produce it.
    for (const outcome of CREATE_OUTCOMES) {
      expect(createdAccount(outcome), outcome).toBe(outcome === "created");
    }
    for (const outcome of DEACTIVATE_OUTCOMES) {
      expect(closedAccount(outcome), outcome).toBe(outcome === "deactivated");
    }
    expect(createdAccount(UNREACHABLE)).toBe(false);
    expect(closedAccount(UNREACHABLE)).toBe(false);
  });
});

describe("canClose", () => {
  it("offers the control on an open account when another open one exists", () => {
    const all = [row(), row({ account_id: 2, name: "Retirement" })];
    expect(canClose(all[0], all)).toBe(true);
  });

  it("offers nothing on an account that is already closed", () => {
    // Nothing to close, and a disabled button would be a question about why.
    const all = [row({ is_active: false }), row({ account_id: 2, name: "Open" })];
    expect(canClose(all[0], all)).toBe(false);
  });

  it("offers nothing on the last open account", () => {
    // The backend refuses it, because closing it would make every transaction entry
    // answer `unknown_account` -- a successful action that breaks a different feature.
    // Drawing the button anyway would be a press with a sentence at the end of it.
    const all = [row(), row({ account_id: 2, name: "Closed", is_active: false })];
    expect(canClose(all[0], all)).toBe(false);
  });

  it("counts open accounts and not rows", () => {
    // Three rows, one open. Counting rows would offer a control the backend refuses, and
    // the failure would only show up on a ledger somebody had already tidied.
    const all = [
      row(),
      row({ account_id: 2, name: "A", is_active: false }),
      row({ account_id: 3, name: "B", is_active: false }),
    ];
    expect(canClose(all[0], all)).toBe(false);
  });
});

describe("the panel", () => {
  it("is the third form `/holdings` can disclose", () => {
    // Adding it to `ADD_FORMS` is what reuses `parseAddForm`, `addHref` and the
    // disclosure; a fourth entry with no title would render the panel's own heading.
    expect(ADD_FORMS).toContain("account");
    expect(ADD_FORMS.length).toBe(3);
  });

  it("has its own panel title, distinct from the other two and from the closed state", () => {
    const titles = [null, ...ADD_FORMS].map(panelTitleKey);
    expect(new Set(titles).size).toBe(titles.length);
  });

  it("carries each action's result in its own query parameter", () => {
    // Two parameters and not one, because they are two actions with two closed sets: a
    // single one would make the page guess which vocabulary a token came from.
    expect(CREATED_PARAM).not.toBe(CLOSED_PARAM);
  });

  it("uses no parameter name that the scope or the disclosure already owns", () => {
    // `CREATED_PARAM` was `account` until a live run showed what that costs: `?account=`
    // is the **scope**, so a create made from a scoped page set the scope and then
    // overwrote it with an outcome token, landing the reader on the combined view with
    // every figure silently about something else. Two parameters sharing a name are one
    // parameter, whatever the code calls them -- so this asserts the whole set is
    // distinct rather than just that these two differ from each other.
    const taken = ["account", "symbol", ADD_PARAM, KIND_PARAM];
    expect(taken).not.toContain(CREATED_PARAM);
    expect(taken).not.toContain(CLOSED_PARAM);
    expect(new Set([...taken, CREATED_PARAM, CLOSED_PARAM]).size).toBe(taken.length + 2);
  });
});

describe("the catalogues", () => {
  it("has copy for every outcome in both sets and both unreachable sentences", () => {
    // `createOutcomeKey` and `closeOutcomeKey` fall back rather than rendering a key, so a
    // missing message is invisible in the browser -- which makes this the only place it can
    // fail loudly.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      for (const outcome of [...CREATE_OUTCOMES, UNREACHABLE, "something_new"]) {
        expect(messages[createOutcomeKey(outcome)], `${locale} create ${outcome}`).toBeTruthy();
      }
      for (const outcome of [...DEACTIVATE_OUTCOMES, UNREACHABLE, "something_new"]) {
        expect(messages[closeOutcomeKey(outcome)], `${locale} close ${outcome}`).toBeTruthy();
      }
    }
  });

  it("has a label for every account kind the column allows, in both locales", () => {
    // The four are mirrored from migration 020's CHECK in `domain/types.ACCOUNT_KINDS`, and
    // `kinds` travels on the wire -- so this is written out rather than imported, which is
    // what makes it a second reader that would notice a fifth kind arriving with no word
    // for it.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      for (const kind of ["brokerage", "retirement", "exchange", "manual"]) {
        expect(messages[kindKey(kind)], `${locale} ${kind}`).toBeTruthy();
      }
    }
  });

  it("says what a closed account is, in the two places one can be met", () => {
    // Two and not three. The panel's token, and the ledger table's account column -- where
    // the id has to stay in the sentence so two closed accounts can be told apart. The
    // scope switcher is **not** one of them: `board.scopeFromParam` resolves an unmatched
    // id to the combined view, so a closed account never reaches it as a scope.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      expect(messages["token.closed"], locale).toBeTruthy();
      expect(messages[CLOSED_ROW_KEY], locale).toContain("{id}");
    }
  });

  it("says that closing deletes nothing, in both locales", () => {
    // The one claim the whole control rests on for a reader: the transactions stay. A
    // locale that lost it would leave somebody believing they had thrown history away.
    for (const locale of ["en", "zh"]) {
      const messages = catalogue(locale);
      expect(messages["account.list.note"], locale).toBeTruthy();
      expect(messages["account.close.outcome.deactivated"], locale).toBeTruthy();
      expect(messages["account.close.outcome.last_active_account"], locale).toBeTruthy();
    }
  });
});
