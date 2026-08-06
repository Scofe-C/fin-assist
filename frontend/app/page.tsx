/**
 * `/` -- portfolio overview.
 *
 * A placeholder in Unit 1. The net-worth KPIs, holdings table and allocation
 * chart wait on Block 03's `GET /v1/positions?as_of= -> PortfolioDTO`
 * (Unit 5).
 *
 * Two display rules have to land together at that point (Block 06):
 *   1. Freshness of an individual number: stale values grey out but still show.
 *   2. Completeness of an aggregate: when coverage < 1.0 the page carries a
 *      banner, and excluded rows render as null rather than 0.
 *
 * Copy here is English. Bilingual UI is an i18n concern for Block 06 and is
 * unrelated to the language the source is written in.
 */

export default function Home() {
  return (
    <main className="p-8">
      <h1 className="text-2xl font-semibold">fin-assist</h1>
      <p className="mt-2 text-sm text-neutral-500">
        Walking skeleton. Portfolio overview lands once /v1/positions exists.
      </p>
    </main>
  );
}
