import { render, screen } from "@testing-library/react";

import { Landing } from "@/components/landing/landing";
import { apiGet } from "@/lib/api";
import { clearApiCache } from "@/lib/use-api";

import { NeedsData } from "./needs-data";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: vi.fn(),
}));

const source = (key: string, title: string, last_success_at: string | null) => ({ key, source: "CDC", title, last_success_at, landing_page: "https://data.cdc.gov" });

function serve(sources: ReturnType<typeof source>[]) {
  clearApiCache();
  vi.mocked(apiGet).mockImplementation(async (path) => ({ data: path === "/api/sources" ? sources : path === "/api/overview" ? { hospitals: { total: 0, rated: 0 } } : [], meta: {} }) as never);
}

describe("before the first download", () => {
  it("names the missing data instead of showing a screen full of blanks", async () => {
    serve([source("cdc_places_county", "PLACES county rates", null), source("cdc_cdi_state", "State trends", "2026-12-28T00:00:00Z")]);
    render(<NeedsData keys={["cdc_places_county", "cdc_cdi_state"]}>CDC doesn’t publish this</NeedsData>);
    expect(await screen.findByText(/hasn’t been downloaded/)).toBeInTheDocument();
    expect(screen.getByText(/PLACES county rates/)).not.toHaveTextContent("State trends");
    expect(screen.queryByText("CDC doesn’t publish this")).not.toBeInTheDocument();
  });

  it("shows the screen once its own data is there", async () => {
    serve([source("cdc_places_county", "PLACES county rates", "2026-12-28T00:00:00Z"), source("cms_hospital_general", "Hospitals", null)]);
    render(<NeedsData keys={["cdc_places_county"]}>Rates</NeedsData>);
    await vi.waitFor(() => expect(apiGet).toHaveBeenCalled());
    expect(await screen.findByText("Rates")).toBeInTheDocument();
  });

  it("tells a visitor on the landing page, which would otherwise load forever", async () => {
    serve([source("cdc_places_county", "PLACES county rates", null)]);
    render(<Landing />);
    expect(await screen.findByRole("link", { name: /download it/i })).toHaveAttribute("href", "/workspace?state=GA");
    expect(screen.queryByText("Loading")).not.toBeInTheDocument();
  });
});
