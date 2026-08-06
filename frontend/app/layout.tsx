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
    <html lang="zh-CN">
      {/* 数字右对齐 + 等宽字体：纵向扫描时小数点对齐才能比大小（06-frontend.md §5） */}
      <body className="antialiased">{children}</body>
    </html>
  );
}
