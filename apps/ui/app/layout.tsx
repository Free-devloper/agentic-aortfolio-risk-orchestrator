import "./globals.css";
import type { Metadata } from "next";
import { IBM_Plex_Sans, IBM_Plex_Serif } from "next/font/google";
import type { ReactNode } from "react";

const sans = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600"] });
const serif = IBM_Plex_Serif({
  subsets: ["latin"],
  weight: ["500", "600"],
  variable: "--font-ibm-plex-serif",
});

export const metadata: Metadata = {
  title: "APRO Risk Dashboard",
  description: "Portfolio risk monitoring dashboard",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className={`${sans.className} ${serif.variable}`}>{children}</body>
    </html>
  );
}
