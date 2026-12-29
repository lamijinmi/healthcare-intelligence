import { Building2, Database, FlaskConical, HeartPulse, LayoutPanelTop, Sigma, type LucideIcon } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  description: string;
  /** Datasets the screen can't do without. */
  needs: string[];
}

export const NAV: NavItem[] = [
  { href: "/workspace", label: "Overview", icon: LayoutPanelTop, description: "One state at a glance", needs: ["cdc_places_county", "cdc_cdi_state", "cms_hospital_general", "cms_geo_variation"] },
  { href: "/workspace/public-health", label: "Public health", icon: HeartPulse, description: "Disease and risk by state and county", needs: ["cdc_places_county", "cdc_cdi_state"] },
  { href: "/workspace/hospitals", label: "Hospitals & Medicare", icon: Building2, description: "Star ratings, quality scores and spending", needs: ["cms_hospital_general", "cms_inpatient_provider", "cms_geo_variation"] },
  { href: "/workspace/trials", label: "Clinical trials", icon: FlaskConical, description: "Search registered studies", needs: [] },
  { href: "/workspace/lab", label: "Data science lab", icon: Sigma, description: "Correlations and models", needs: ["cdc_places_county"] },
  { href: "/workspace/sources", label: "Sources", icon: Database, description: "Where the data comes from and what is missing", needs: [] },
];

export function isActive(pathname: string, href: string): boolean {
  return href === "/workspace" ? pathname === href : pathname.startsWith(href);
}
