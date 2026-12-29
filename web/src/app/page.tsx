import type { Metadata } from "next";

import { Landing } from "@/components/landing/landing";

export const metadata: Metadata = {
  title: "Healthcare Intelligence: read the label on a U.S. county",
};

export default function HomePage() {
  return <Landing />;
}
