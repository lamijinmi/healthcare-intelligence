import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { apiGet, ApiRequestError } from "@/lib/api";

import { CountyLabel } from "./facts-label";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiGet: vi.fn(),
}));

it("offers another try when a county's figures don't load", async () => {
  vi.mocked(apiGet).mockRejectedValueOnce(new ApiRequestError("down", 0));
  render(<CountyLabel fips="13135" place="Gwinnett, GA" population={952_455} />);
  const retry = await screen.findByRole("button", { name: "Retry" });
  vi.mocked(apiGet).mockResolvedValue({ data: [{ measure_id: "DIABETES", value: 12.6, us_value: 11.5, year: 2023, low_ci: 11, high_ci: 14.2 }], meta: {} } as never);
  await userEvent.click(retry);
  expect(await screen.findByText("12.6%")).toBeInTheDocument();
});
