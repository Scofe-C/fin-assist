import next from "eslint-config-next";

/**
 * CI 门禁（docs/blocks/06-frontend.md:206）：
 *   grep -rE "parseFloat|Number\(" frontend/ 除 lib/money.ts 外为空
 *   （eslint 规则 + CI 双保险）
 *
 * 为什么这条值得一道专门的门禁：JS 的 number 是 IEEE 754 双精度，
 * 0.1 + 0.2 !== 0.3。任何一次 parseFloat 都会把后端辛苦用 Decimal 算出来的
 * 金额悄悄降级成浮点，而错误只有几分钱、只在特定数值上出现，
 * 看代码是看不出来的。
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
          message: "金额一律用 decimal.js。格式化走 lib/money.ts，那是唯一入口。",
        },
        {
          name: "parseInt",
          message: "解析数字请用 lib/money.ts；确需整数解析时在那里加函数。",
        },
        {
          name: "Number",
          message: "金额一律用 decimal.js。格式化走 lib/money.ts，那是唯一入口。",
        },
      ],
    },
  },
  {
    // 唯一豁免。见 lib/money.ts 顶部说明。
    files: ["lib/money.ts"],
    rules: { "no-restricted-globals": "off" },
  },
];

export default config;
