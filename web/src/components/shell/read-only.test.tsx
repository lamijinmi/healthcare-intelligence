import { render, screen } from "@testing-library/react";

import TrialsPage from "@/app/workspace/trials/page";
import { apiGet } from "@/lib/api";
import { GeoProvider } from "@/lib/geo-context";
import { clearApiCache } from "@/lib/use-api";

import { TopBar } from "./topbar";

vi.mock("next/navigation", () => ({
  usePathname: () => "/workspace/trials",
  useSearchParams: () => new URLSearchParams(),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: vi.fn(),
}));

function show(readOnly: boolean) {
  clearApiCache();
  vi.mocked(apiGet).mockImplementation(async (path) => ({ data: path === "/api/sources/updates" ? { newer: [], unchecked: [] } : [], meta: { read_only: readOnly } }) as never);
  render(
    <GeoProvider>
      <TopBar />
      <TrialsPage />
    </GeoProvider>,
  );
}

it("offers no refresh or new search on a public copy, because the server would refuse both", async () => {
  show(true);
  expect(await screen.findByText(/copy is read-only/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /refresh/i })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /search clinicaltrials/i })).not.toBeInTheDocument();
});

it("offers both on your own copy", async () => {
  show(false);
  expect(await screen.findByRole("button", { name: /refresh/i })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: /search clinicaltrials/i })).toBeInTheDocument();
});
