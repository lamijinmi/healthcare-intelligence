import type { Metadata, Viewport } from "next";
import { Public_Sans } from "next/font/google";

import "./globals.css";

// Public Sans is the U.S. government's own typeface (USWDS), drawn from the Franklin Gothic used on food labels.
const publicSans = Public_Sans({ subsets: ["latin"], variable: "--font-public-sans", display: "swap" });

export const metadata: Metadata = {
  // Link previews need a full address for opengraph-image.png.
  metadataBase: new URL("https://healthcare-intelligence-production.up.railway.app"),
  title: { default: "Healthcare Intelligence", template: "%s · Healthcare Intelligence" },
  description: "Compare any two U.S. counties on diabetes, smoking, insurance and more, using the numbers CDC, CMS and ClinicalTrials.gov publish.",
};

export const viewport: Viewport = { themeColor: "#f59ab5" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={publicSans.variable}>
      <body>{children}</body>
    </html>
  );
}
