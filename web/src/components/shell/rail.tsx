"use client";

import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { Tip } from "@/components/ui/controls";
import { cn } from "@/lib/cn";
import { useGeo, withGeo } from "@/lib/geo-context";

import { Wordmark } from "./wordmark";
import { isActive, NAV } from "./nav";

export function NavLinks({ collapsed = false, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const pathname = usePathname();
  const { geo } = useGeo();
  return (
    <nav aria-label="Main">
      <ul className="border-b border-ink">
        {NAV.map((item) => {
          const active = isActive(pathname, item.href);
          const link = (
            <Link
              href={withGeo(item.href, geo)}
              onClick={onNavigate}
              aria-current={active ? "page" : undefined}
              className={cn("flex h-11 items-center px-4 text-base font-bold", active ? "bg-ink text-on-ink" : "hover:bg-page", collapsed && "justify-center px-0")}
            >
              {collapsed ? <item.icon className="size-5" aria-hidden /> : null}
              <span className={cn(collapsed && "sr-only")}>{item.label}</span>
            </Link>
          );
          return (
            <li key={item.href} className="border-t border-ink">
              {collapsed ? <Tip content={item.label}>{link}</Tip> : link}
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

export function Rail({ collapsed, onToggle }: { collapsed: boolean; onToggle: () => void }) {
  return (
    <aside className={cn("on-pink sticky top-0 hidden h-dvh shrink-0 flex-col bg-pink text-ink lg:flex", collapsed ? "w-(--spacing-rail-collapsed)" : "w-(--spacing-rail)")}>
      <Link href="/" aria-label="Healthcare Intelligence, home" className={cn("flex h-24 items-end pb-4", collapsed ? "justify-center" : "px-4")}>
        <Wordmark compact={collapsed} />
      </Link>
      <div className="flex-1 overflow-y-auto border-t-[12px] border-ink">
        <NavLinks collapsed={collapsed} />
      </div>
      <button type="button" onClick={onToggle} aria-label={collapsed ? "Expand menu" : "Collapse menu"} aria-expanded={!collapsed} className="flex h-11 items-center justify-center gap-2 border-t border-ink text-sm font-bold hover:bg-page">
        {collapsed ? <PanelLeftOpen className="size-4" aria-hidden /> : <PanelLeftClose className="size-4" aria-hidden />}
        {!collapsed ? "Collapse" : null}
      </button>
    </aside>
  );
}
