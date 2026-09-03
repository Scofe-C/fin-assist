import next from "eslint-config-next";

/**
 * CI gate (Block 06):
 *   `parseFloat`, `Number(` and `.toNumber(` must not appear in frontend/
 *   except in lib/money.ts -- enforced by both an eslint rule and a text scan,
 *   on purpose. The scan is `scripts/check_frontend_money.py`, which owns the
 *   patterns; this file is exempt from it because it names the literals.
 *
 * Why this warrants a dedicated gate: a JS number is an IEEE 754 double, so
 * 0.1 + 0.2 !== 0.3. Any single parseFloat quietly demotes an amount the
 * backend computed with Decimal into a float, and the error is a few cents,
 * shows up only on particular values, and cannot be spotted by reading the
 * code.
 */
const config = [
  ...next,
  {
    ignores: [".next/**", "node_modules/**", "next-env.d.ts"],
  },
  {
    rules: {
      "no-restricted-globals": [
        "error",
        {
          name: "parseFloat",
          message: "Money is always decimal.js. Formatting goes through lib/money.ts.",
        },
        {
          name: "parseInt",
          message: "Parse numbers via lib/money.ts; add a helper there if one is needed.",
        },
        {
          name: "Number",
          message: "Money is always decimal.js. Formatting goes through lib/money.ts.",
        },
      ],
      // decimal.js's own escape hatch. `new Decimal(s).toNumber()` passes both
      // belts above -- no restricted global, no `parseFloat` for the grep to find
      // -- and lands the value in an IEEE 754 double anyway. A chart axis is the
      // first honest reason anyone will reach for it, which is exactly when the
      // rule needs to already exist.
      "no-restricted-syntax": [
        "error",
        {
          selector: "MemberExpression[property.name='toNumber']",
          message:
            "toNumber() demotes a Decimal to a float. Keep the string, or add a " +
            "helper in lib/money.ts where the exemption is reviewed.",
        },
      ],
    },
  },
  {
    // The one exemption. See the header of lib/money.ts.
    files: ["lib/money.ts"],
    rules: { "no-restricted-globals": "off", "no-restricted-syntax": "off" },
  },
];

export default config;
