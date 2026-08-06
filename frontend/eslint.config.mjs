import next from "eslint-config-next";

/**
 * CI gate (Block 06):
 *   `grep -rE "parseFloat|Number\(" frontend/` must be empty except for
 *   lib/money.ts -- enforced by both an eslint rule and a grep, on purpose.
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
    },
  },
  {
    // The one exemption. See the header of lib/money.ts.
    files: ["lib/money.ts"],
    rules: { "no-restricted-globals": "off" },
  },
];

export default config;
