import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "fin-assist",
  description: "Personal finance assistant",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body className="antialiased">{children}</body>
    </html>
  );
}
