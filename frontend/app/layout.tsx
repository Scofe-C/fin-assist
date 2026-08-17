import type { Metadata } from "next";
import Link from "next/link";

import { translator } from "../lib/i18n";
import { currentLocale } from "../lib/locale";
import "./globals.css";

export const metadata: Metadata = {
  title: "fin-assist",
  description: "Personal finance assistant",
};

/**
 * One hairline header and nothing else. No sidebar, no logo block, no card shell:
 * there are two pages, and chrome that outweighs the content is the first thing
 * that makes a tool look like a demo of a tool.
 */
export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const locale = await currentLocale();
  const t = translator(locale);

  return (
    <html lang={locale}>
      <body className="antialiased">
        <header className="border-border flex items-baseline gap-6 border-b px-4 py-2">
          <span className="mono text-foreground text-sm font-semibold">{t("app.title")}</span>
          <nav className="label flex gap-4">
            <Link className="hover:text-foreground" href="/">
              {t("nav.board")}
            </Link>
            <Link className="hover:text-foreground" href="/chat">
              {t("nav.chat")}
            </Link>
          </nav>
        </header>
        <main className="px-4 py-4">{children}</main>
      </body>
    </html>
  );
}
