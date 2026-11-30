import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import { SimProvider } from "@/lib/sim";
import "./globals.css";

export const metadata: Metadata = {
  title: "MTS Guardian",
  description: "MTS 장애 손님 보호 시스템 (모의 환경, 실제 체결 없음)",
};

const NAV = [
  ["/customer", "손님 MTS (모의)"],
  ["/ops", "운영 콘솔"],
  ["/counselor", "상담원 도우미"],
] as const;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="ko">
      <body className="min-h-screen">
        <SimProvider>
          <header className="border-b border-border bg-surface">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
              <Link href="/" className="font-semibold">
                MTS Guardian
              </Link>
              <nav className="flex gap-3 text-sm">
                {NAV.map(([href, label]) => (
                  <Link key={href} href={href} className="text-muted hover:text-text">
                    {label}
                  </Link>
                ))}
              </nav>
              <span className="ml-auto text-xs text-muted">연습용 모의 환경 · 실제 주문·체결 없음</span>
            </div>
          </header>
          <main className="mx-auto max-w-6xl px-4 py-6">{children}</main>
        </SimProvider>
      </body>
    </html>
  );
}
