import { describe, expect, it } from "vitest";

import { MISSING, fmtMoney, fmtPct, fmtQty, fmtSignedMoney } from "../lib/money";

/**
 * `lib/money.ts` is the only file allowed to touch a JS number, and until now it
 * had no test. The invariant it exists for -- absent and zero never share a
 * representation -- is the one asserted hardest here.
 */
describe("fmtMoney", () => {
  it("groups thousands and keeps two decimals", () => {
    expect(fmtMoney("61250.1", "USD")).toBe("61,250.10 USD");
    expect(fmtMoney("1000", "USD")).toBe("1,000.00 USD");
    expect(fmtMoney("999.999", "USD")).toBe("1,000.00 USD");
  });

  it("renders absent distinctly from zero", () => {
    expect(fmtMoney(null, "USD")).toBe(MISSING);
    expect(fmtMoney(undefined, "USD")).toBe(MISSING);
    expect(fmtMoney("", "USD")).toBe(MISSING);
    expect(fmtMoney("0", "USD")).toBe("0.00 USD");
    expect(fmtMoney(null, "USD")).not.toBe(fmtMoney("0", "USD"));
  });

  it("is an em dash and not a zero-width nothing", () => {
    // Built from a codepoint so money.ts itself stays ASCII; assert the glyph is
    // actually visible, because an empty MISSING would render as absence-shaped
    // whitespace.
    expect(MISSING).toBe(String.fromCharCode(0x2014));
    expect(MISSING.trim().length).toBe(1);
  });

  it("does not lose precision the backend sent", () => {
    // The string arrives already serialized by format(d.normalize(), 'f'), so a
    // large amount must not turn into scientific notation on the way through.
    expect(fmtMoney("1234567890.55", "USD")).toBe("1,234,567,890.55 USD");
  });
});

describe("fmtPct", () => {
  it("reads a stored ratio as a percentage", () => {
    expect(fmtPct("0.06000007")).toBe("6.00%");
    expect(fmtPct("-0.0324")).toBe("-3.24%");
    expect(fmtPct("0.05", 1)).toBe("5.0%");
  });

  it("renders absent distinctly from zero", () => {
    expect(fmtPct(null)).toBe(MISSING);
    expect(fmtPct("0")).toBe("0.00%");
  });
});

describe("fmtQty", () => {
  it("drops trailing zeros without rounding significant digits", () => {
    // A rounded quantity makes a position stop reconciling, which is why this is
    // the one formatter that does not fix the decimal places.
    expect(fmtQty("0.10000000")).toBe("0.1");
    expect(fmtQty("0.000000015")).toBe("0.000000015");
    expect(fmtQty("2.000")).toBe("2");
  });

  it("renders absent distinctly from zero", () => {
    expect(fmtQty(null)).toBe(MISSING);
    expect(fmtQty("0")).toBe("0");
  });
});

describe("fmtSignedMoney", () => {
  it("signs both directions explicitly", () => {
    expect(fmtSignedMoney("120.5", "USD")).toBe("+120.50 USD");
    expect(fmtSignedMoney("-120.5", "USD")).toBe("-120.50 USD");
    // Zero reads as a gain rather than a loss, which is the conventional choice
    // and worth pinning so it cannot drift silently.
    expect(fmtSignedMoney("0", "USD")).toBe("+0.00 USD");
  });

  it("renders absent distinctly from zero", () => {
    expect(fmtSignedMoney(null, "USD")).toBe(MISSING);
  });
});
