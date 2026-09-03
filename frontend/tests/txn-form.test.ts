import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import {
  ADD_FORMS,
  ADD_PARAM,
  KIND_PARAM,
  UNREACHABLE,
  WRITE_OUTCOMES,
  addHref,
  addOpenKey,
  fieldsFor,
  instrumentLabel,
  kindHref,
  kindKey,
  nothingToEnter,
  outcomeKey,
  panelTitleKey,
  parseAddForm,
  parseKind,
  kindNoteKey,
  priceLabelKey,
  wroteRow,
} from "../lib/txn-form";
import type { Instrument } from "../lib/txn-form";

/**
 * Every decision the transaction form makes, and the closed set that cannot be typed.
 *
 * `outcome` arrives from the API as a bare `string` -- a Python tuple does not survive
 * into a JSON Schema -- so `WRITE_OUTCOMES` is mirrored by hand and pinned here against
 * **both** catalogues. `settings-view.test.ts` and `reports-view.test.ts` do the same
 * thing for the same reason: a token with no phrase renders as itself, which reads as
 * deliberate rather than as a gap.
 *
 * On this form the two that matter most are `written` and `already_written`. They are
 * the successful ends of two different things -- an append and a replay -- and one
 * sentence for both would tell somebody who pressed twice that they had entered two
 * transactions into a table with no delete.
 */

const MESSAGES = ["en", "zh"].map((locale) => ({
  locale,
  keys: new Set(
    Object.keys(
      JSON.parse(
        readFileSync(join(__dirname, "..", "messages", `${locale}.json`), "utf8"),
      ) as Record<string, string>,
    ),
  ),
}));

// `domain/ledger.FOLDABLE_KINDS`. Written out rather than imported from the wire type,
// because the point of the assertions below is that the *catalogue* offers these six --
// and a test that read its expectation from the same place the code does would agree
// with any answer at all.
const FOLDABLE = ["buy", "sell", "dividend", "split", "transfer_in", "transfer_out"];

describe("the outcome vocabulary", () => {
  it("has a sentence in both catalogues for every outcome", () => {
    for (const { locale, keys } of MESSAGES) {
      for (const outcome of WRITE_OUTCOMES) {
        expect(keys, `${outcome} in ${locale}`).toContain(outcomeKey(outcome));
      }
    }
  });

  it("has a sentence for an API that did not answer at all", () => {
    for (const { locale, keys } of MESSAGES) {
      expect(keys, locale).toContain(outcomeKey(UNREACHABLE));
    }
  });

  it("falls back rather than rendering a token a reader would see raw", () => {
    // A backend outcome this build has no copy for reads as "something happened this
    // page does not understand", which is true -- rather than as an English word in
    // the middle of a Chinese page.
    expect(outcomeKey("something_new")).toBe(outcomeKey(UNREACHABLE));
  });

  it("counts only an append as having written a row", () => {
    expect(wroteRow("written")).toBe(true);
    // The successful end of a replay. Nothing was appended by the press that produced
    // it, and three things on the page ask this question.
    expect(wroteRow("already_written")).toBe(false);
    expect(wroteRow("missing_price")).toBe(false);
    expect(wroteRow(UNREACHABLE)).toBe(false);
  });
});

describe("the kind labels", () => {
  it("reuses the ledger table's own words", () => {
    // `txn.kind.*` is the holding detail page's vocabulary. Two sets of words for
    // `buy` would let the form and the table it writes into disagree about what a
    // reader is looking at.
    for (const { locale, keys } of MESSAGES) {
      for (const kind of FOLDABLE) {
        expect(keys, `${kind} in ${locale}`).toContain(kindKey(kind));
      }
    }
  });

  it("labels a dividend's amount as cash per share", () => {
    // The `price` column is overloaded for a dividend, and calling that box "price per
    // unit" is how somebody comes to type a trade price into it -- which is exactly
    // what the demo fixture records happening the first time it met real bars.
    expect(priceLabelKey("dividend")).not.toBe(priceLabelKey("buy"));
    for (const { locale, keys } of MESSAGES) {
      expect(keys, locale).toContain(priceLabelKey("dividend"));
      expect(keys, locale).toContain(priceLabelKey("buy"));
    }
  });

  it("gives the two transfers two labels, and neither is the trade price", () => {
    // The assertion is that all four are **distinct**, and it is the point of the
    // function. A transfer in wants the cost basis from the other broker and a transfer
    // out wants what the shares were worth as they left; typing today's price into the
    // first zeroes out every gain the position has made, and the figure that comes back
    // looks entirely reasonable. One shared label is how that happens.
    const labels = FOLDABLE.map(priceLabelKey);
    expect(new Set(labels).size).toBe(4);
    expect(priceLabelKey("transfer_in")).not.toBe(priceLabelKey("transfer_out"));
    for (const { locale, keys } of MESSAGES) {
      for (const kind of FOLDABLE) {
        expect(keys, `${kind} in ${locale}`).toContain(priceLabelKey(kind));
      }
    }
  });
});

describe("the sentence a kind carries", () => {
  it("has copy in both catalogues for every kind that needs one", () => {
    // Four of the six do. The note is the only place the form says what a number *means*,
    // and for a transfer that is the difference between a cost basis and a market value --
    // the mistake with no visible symptom, because either figure folds without complaint.
    for (const kind of FOLDABLE) {
      const key = kindNoteKey(kind);
      if (key === null) continue;
      for (const { locale, keys } of MESSAGES) {
        expect(keys, `${kind} in ${locale}`).toContain(key);
      }
    }
  });

  it("gives the four kinds that need a note four different notes", () => {
    const notes = FOLDABLE.map(kindNoteKey).filter((key) => key !== null);
    expect(notes).toHaveLength(4);
    expect(new Set(notes).size).toBe(4);
  });

  it("answers null for a plain trade rather than an empty string", () => {
    // `null` and `""` render the same and mean different things, and only one of them can
    // be branched on without asking about length. `TxnForm` reads this to decide whether
    // to draw the paragraph at all.
    expect(kindNoteKey("buy")).toBeNull();
    expect(kindNoteKey("sell")).toBeNull();
    expect(kindNoteKey("nonsense")).toBeNull();
  });
});

describe("which fields a kind needs", () => {
  it("gives every kind but a split a quantity and an amount", () => {
    for (const kind of FOLDABLE.filter((kind) => kind !== "split")) {
      expect(fieldsFor(kind), kind).toMatchObject({ quantity: true, price: true, ratio: false });
    }
  });

  it("requires a price for a transfer, which the schema does not", () => {
    // `need_px` covers only `buy` and `sell`, so the database would take a priceless
    // transfer. `check_entry` refuses it, because folding one lands the position at an
    // average cost of zero and reports all of it as profit. This form must therefore draw
    // the box: a form that omitted it could only ever produce `missing_price`.
    expect(fieldsFor("transfer_in").price).toBe(true);
    expect(fieldsFor("transfer_out").price).toBe(true);
  });

  it("gives a split a ratio and no quantity", () => {
    // A split's `quantity` column is not a position delta and nothing reads it, so a
    // quantity box on this form would be a field whose value goes nowhere.
    expect(fieldsFor("split")).toEqual({
      quantity: false,
      price: false,
      fee: false,
      ratio: true,
    });
  });

  it("draws something for a kind it does not recognise", () => {
    // The backend refuses the kind anyway, so the reader gets a sentence. A form with
    // a submit button and no inputs would read as broken instead.
    expect(fieldsFor("nonsense")).toEqual(fieldsFor("buy"));
  });
});

describe("which form the URL asks for", () => {
  it("reads a known form", () => {
    expect(parseAddForm({ [ADD_PARAM]: "txn" })).toBe("txn");
  });

  it("falls back to none rather than throwing", () => {
    expect(parseAddForm({ [ADD_PARAM]: "nonsense" })).toBeNull();
    expect(parseAddForm({})).toBeNull();
  });

  it("takes the first of a repeated parameter", () => {
    // `?add=txn&add=txn` is a URL a person can type.
    expect(parseAddForm({ [ADD_PARAM]: ["txn", "other"] })).toBe("txn");
  });

  it("omits the parameter entirely when no form is open", () => {
    // Same discipline as `viewQuery`: a default view produces a bare path, so the link
    // a reader shares is the same link for everyone.
    expect(addHref("/holdings", null, null)).toBe("/holdings");
  });

  it("carries the scope in both directions", () => {
    expect(addHref("/holdings", 3, "txn")).toBe(`/holdings?account=3&${ADD_PARAM}=txn`);
    expect(addHref("/holdings", 3, null)).toBe("/holdings?account=3");
  });

  it("knows about exactly the forms this build has", () => {
    // Unit 43 made this three. The `account` panel is the odd one and earns its place: it
    // is the only one that is not purely a form, because an account can be closed and the
    // list of what exists has to sit beside the control that adds to it.
    expect([...ADD_FORMS]).toEqual(["txn", "instrument", "account"]);
  });

  it("titles the panel for the form that is open, and for neither when none is", () => {
    // A panel headed "Add a transaction" with an "add an instrument" link under it names
    // one of its controls and hides the others. It was wrong for exactly as long as the
    // decision lived in JSX, which is the argument this whole module is written on.
    //
    // Derived from `ADD_FORMS` rather than listed, so a fourth form with no title of its
    // own fails here instead of silently rendering the closed panel's heading.
    const keys = [panelTitleKey(null), ...ADD_FORMS.map(panelTitleKey)];
    expect(new Set(keys).size).toBe(ADD_FORMS.length + 1);
    for (const { locale, keys: catalogue } of MESSAGES) {
      for (const key of keys) expect(catalogue, `${key} in ${locale}`).toContain(key);
    }
  });

  it("reads every form the parameter can name", () => {
    // All of them go through one parameter, because what they share is the disclosure.
    // What they do not share is the write: a transaction needs a rendered idempotency key
    // and the other two do not, because their identities are natural keys.
    for (const form of ADD_FORMS) {
      expect(parseAddForm({ [ADD_PARAM]: form })).toBe(form);
    }
  });
});

describe("which kind the form is filled for", () => {
  const offered = ["buy", "dividend", "sell", "split"];

  it("takes the kind from the URL when it was offered", () => {
    expect(parseKind({ [KIND_PARAM]: "split" }, offered)).toBe("split");
  });

  it("takes the first offered kind rather than a literal", () => {
    // So this module has no opinion about what `buy` is. The offer comes from
    // `domain/ledger.ENTERABLE_KINDS` over the wire.
    expect(parseKind({}, offered)).toBe("buy");
    expect(parseKind({}, ["dividend", "split"])).toBe("dividend");
  });

  it("refuses a kind the backend did not offer", () => {
    // The important direction, and `fee` is the example now that the transfers are
    // enterable: a kind with no folding rule must not be drawn, because one row of it
    // puts every page that folds this ledger into its whole-page refusal state. Note that
    // `offered` here is a fixture and not the real catalogue -- the claim is about the
    // *offer* being the arbiter, so a kind absent from this list is refused whether or not
    // the backend folds it.
    expect(parseKind({ [KIND_PARAM]: "fee" }, offered)).toBe("buy");
    expect(parseKind({ [KIND_PARAM]: "transfer_in" }, offered)).toBe("buy");
  });

  it("answers null when nothing is offered", () => {
    expect(parseKind({ [KIND_PARAM]: "buy" }, [])).toBeNull();
  });

  it("keeps the form open and carries the scope when a kind changes", () => {
    expect(kindHref("/holdings", 2, "split")).toBe(
      `/holdings?account=2&${ADD_PARAM}=txn&${KIND_PARAM}=split`,
    );
    expect(kindHref("/holdings", null, "buy")).toBe(
      `/holdings?${ADD_PARAM}=txn&${KIND_PARAM}=buy`,
    );
  });
});

describe("the selector row", () => {
  const base: Instrument = {
    id: 1,
    display_symbol: "AAPL",
    exchange: "XNAS",
    currency: "USD",
    asset_class: "equity",
    name: "Apple Inc.",
  };

  it("names the currency, because the form has no field for it", () => {
    // `services/ledger` reads the currency off the instrument, so there is nothing to
    // submit -- and a reader typing a price into a box with no currency beside it is a
    // reader guessing.
    expect(instrumentLabel(base)).toContain("USD");
    expect(instrumentLabel(base)).toContain("AAPL");
  });

  it("renders an instrument with no name without a trailing separator", () => {
    expect(instrumentLabel({ ...base, name: null })).toBe("AAPL (XNAS, USD)");
  });
});

describe("the way out of a form that cannot be drawn", () => {
  it("draws nothing when both lists have something in them", () => {
    expect(nothingToEnter({ instruments: 3, accounts: 2 })).toBeNull();
    expect(nothingToEnter({ instruments: 1, accounts: 1 })).toBeNull();
  });

  it("answers the two causes separately, and points each at its own remedy", () => {
    // The whole of this unit. One sentence for both causes is an `or` the reader cannot
    // resolve, and it named neither remedy.
    const noInstruments = nothingToEnter({ instruments: 0, accounts: 2 });
    const noAccounts = nothingToEnter({ instruments: 3, accounts: 0 });

    expect(noInstruments?.messageKey).not.toBe(noAccounts?.messageKey);
    expect(noInstruments?.forms).toEqual(["instrument"]);
    expect(noAccounts?.forms).toEqual(["account"]);
  });

  it("has a third answer when both are empty, not one of the other two", () => {
    const both = nothingToEnter({ instruments: 0, accounts: 0 });
    const keys = [
      nothingToEnter({ instruments: 0, accounts: 2 })?.messageKey,
      nothingToEnter({ instruments: 3, accounts: 0 })?.messageKey,
      both?.messageKey,
    ];
    expect(new Set(keys).size).toBe(3);
    // Both remedies, instrument first: an account with nothing to hold is not a state
    // this form can be entered from either.
    expect(both?.forms).toEqual(["instrument", "account"]);
  });

  it("has copy in both catalogues for every sentence it can produce", () => {
    const cases = [
      { instruments: 0, accounts: 2 },
      { instruments: 3, accounts: 0 },
      { instruments: 0, accounts: 0 },
    ];
    for (const { keys, locale } of MESSAGES) {
      for (const counts of cases) {
        const answer = nothingToEnter(counts);
        expect(answer, `${JSON.stringify(counts)} draws nothing`).not.toBeNull();
        expect(keys.has(answer!.messageKey), `${locale} ${answer!.messageKey}`).toBe(true);
        // A way out with no label is a button reading as its own key.
        for (const form of answer!.forms) {
          expect(keys.has(addOpenKey(form)), `${locale} ${addOpenKey(form)}`).toBe(true);
        }
      }
    }
  });

  it("names a form the panel can actually open", () => {
    // A link to a form `parseAddForm` does not recognise lands on the closed panel, which
    // is a dead end whose only control does nothing -- the defect this unit exists to fix,
    // one step further along.
    for (const counts of [
      { instruments: 0, accounts: 2 },
      { instruments: 3, accounts: 0 },
      { instruments: 0, accounts: 0 },
    ]) {
      for (const form of nothingToEnter(counts)!.forms) {
        expect(ADD_FORMS as readonly string[]).toContain(form);
        expect(parseAddForm({ [ADD_PARAM]: form })).toBe(form);
      }
    }
  });
});

describe("the label a disclosure control wears", () => {
  it("has copy in both catalogues for every form the panel offers", () => {
    for (const { keys, locale } of MESSAGES) {
      for (const form of ADD_FORMS) {
        expect(keys.has(addOpenKey(form)), `${locale} ${addOpenKey(form)}`).toBe(true);
      }
    }
  });

  it("gives each form its own label", () => {
    expect(new Set(ADD_FORMS.map(addOpenKey)).size).toBe(ADD_FORMS.length);
  });

  it("points a reader who cannot find their symbol at the step that adds one", () => {
    // The sentence under the selector, and the link beside it. Both catalogues, because
    // the whole complaint was that nothing said the two steps were connected.
    for (const { keys, locale } of MESSAGES) {
      expect(keys.has("txn.add.not_listed"), `${locale} txn.add.not_listed`).toBe(true);
      expect(keys.has(addOpenKey("instrument")), locale).toBe(true);
    }
  });
});
