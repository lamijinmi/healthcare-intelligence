"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

import { GeoProvider } from "@/lib/geo-context";
import { setRailCollapsed, useRailCollapsed } from "@/lib/rail-preference";

import { isActive, NAV } from "./nav";
import { NeedsData } from "./needs-data";
import { Rail } from "./rail";
import { TopBar } from "./topbar";

export function WorkspaceShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const collapsed = useRailCollapsed();
  const toggle = () => setRailCollapsed(!collapsed);

  return (
    <GeoProvider>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50  focus:bg-ink focus:px-3 focus:py-2 focus:text-on-ink">
        Skip to content
      </a>
      <div className="flex min-h-dvh">
        <Rail collapsed={collapsed} onToggle={toggle} />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <main
            id="main"
            key={pathname}
            className="w-full max-w-[84rem] flex-1 px-4 pt-8 pb-20 sm:px-6 lg:px-10"
          >
            <NeedsData keys={NAV.find((item) => isActive(pathname, item.href))?.needs ?? []}>{children}</NeedsData>
          </main>
        </div>
      </div>
    </GeoProvider>
  );
}
