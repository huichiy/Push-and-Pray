import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: "Push-and-Pray",
  description: "Quotations for metal fabrication.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <header>
          <Link href="/">Push-and-Pray</Link>
          <nav aria-label="Main navigation">
            <Link href="/review">Review</Link>
            <Link href="/evaluation">Evaluation</Link>
          </nav>
        </header>
        <main>{children}</main>
      </body>
    </html>
  );
}
