/**
 * 金额 / 比率 / 数量的唯一格式化入口。
 *
 * docs/blocks/06-frontend.md §5：
 *   唯一入口。输入是后端给的字符串，输出是显示字符串。
 *   内部用 decimal.js，绝不 parseFloat / Number()。
 *
 * **本文件是全仓唯一允许出现 Number() / parseFloat 的地方**，由 eslint 规则
 * no-restricted-globals 强制（eslint.config.mjs 里对本文件开了豁免）。
 * 实际上下面一次都没用到它们——豁免存在是为了 decimal.js 内部或将来确实
 * 需要时有一个合法落点，而不是让豁免散落到别处。
 *
 * 后端在 JSON 边界一律给字符串（CLAUDE.md Conventions），序列化入口是
 * `format(d.normalize(), 'f')`。所以这里收到的永远是十进制定点字符串，
 * 不会有科学计数法。
 */

import Decimal from "decimal.js";

/**
 * 「缺失」与「零」永不共用一个表示（CLAUDE.md Convention）。
 * 后端把算不出来的值给成 null，前端必须渲染成与 0 不同的东西。
 */
export const MISSING = "—";

function parse(s: string | null | undefined): Decimal | null {
  if (s === null || s === undefined || s === "") return null;
  const d = new Decimal(s);
  return d.isFinite() ? d : null;
}

/** 金额。currency 是 ISO 4217 三字母码。 */
export function fmtMoney(s: string | null | undefined, currency: string): string {
  const d = parse(s);
  if (d === null) return MISSING;
  const [whole, frac = ""] = d.toFixed(2).split(".");
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${grouped}.${frac} ${currency}`;
}

/** 比率。后端存小数（0.05 = 5%），显示成百分比。 */
export function fmtPct(s: string | null | undefined, dp = 2): string {
  const d = parse(s);
  if (d === null) return MISSING;
  return `${d.times(100).toFixed(dp)}%`;
}

/**
 * 数量。crypto 的小数位可以很长，尾部零去掉但不四舍五入掉有效位——
 * 数量被四舍五入会让持仓对不上账。
 */
export function fmtQty(s: string | null | undefined): string {
  const d = parse(s);
  if (d === null) return MISSING;
  return d.toFixed().replace(/(\.\d*?)0+$/, "$1").replace(/\.$/, "");
}

/** 带符号的金额，用于盈亏。 */
export function fmtSignedMoney(s: string | null | undefined, currency: string): string {
  const d = parse(s);
  if (d === null) return MISSING;
  const sign = d.isNegative() ? "" : "+";
  return `${sign}${fmtMoney(s, currency)}`;
}
