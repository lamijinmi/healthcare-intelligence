import type { Metadata } from "next";

export const metadata: Metadata = { title: "Hospitals and Medicare" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return children;
}
