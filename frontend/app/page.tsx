/**
 * `/` 持仓总览。
 *
 * Unit 1 是占位：净值 KPI + 持仓表 + 配置图要等 Block 03 的
 * `GET /v1/positions?as_of= → PortfolioDTO` 就位（Unit 5）。
 *
 * 届时两条显示规则必须一起落地（06-frontend.md §5）：
 *   1. 单个数字的新鲜度：stale 灰化仍显示
 *   2. 聚合值的完整性：coverage < 1.0 时整页顶部一条警告，
 *      且被排除的行渲染成 null 而非 0
 */

export default function Home() {
  return (
    <main className="p-8">
      <h1 className="text-2xl font-semibold">fin-assist</h1>
      <p className="mt-2 text-sm text-neutral-500">
        Walking skeleton — 持仓总览待 Block 03 的 /v1/positions 就位。
      </p>
    </main>
  );
}
