import type { Metadata } from "next";
import { Suspense } from "react";

import { WorkspaceShell } from "@/components/shell/workspace-shell";

export const metadata: Metadata = { title: { default: "Overview", template: "%s · Healthcare Intelligence" } };

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  // The shell reads ?state= from the URL, which requires a Suspense boundary.
  return (
    <Suspense fallback={<div className="min-h-dvh" />}>
      <WorkspaceShell>{children}</WorkspaceShell>
    </Suspense>
  );
}
