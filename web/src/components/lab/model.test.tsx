import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { apiPost } from "@/lib/api";
import type { LabModel, LabRequest } from "@/lib/types";

import { ModelView } from "./model";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  apiPost: vi.fn(),
}));

const request: LabRequest = { kind: "places", value_type: "AgeAdjPrv", state: "" };
const labels = { DIABETES: "Diabetes", OBESITY: "Obesity" };
const model = (test: { r2: number; r2_low: number; r2_high: number }): LabModel => ({
  model_type: "ridge",
  target: "DIABETES",
  features: ["OBESITY"],
  labels,
  n_train: 1724,
  n_test: 575,
  n_splits: 200,
  lost_to_guessing: 0,
  split: "whole states held back (10 of 40)",
  metrics: [
    { split: "train", r2: 0.7, r2_low: 0.65, r2_high: 0.75, mae: 1, rmse: 1.2 },
    { split: "test", ...test, mae: 1.4, rmse: 1.8 },
    { split: "test baseline (train mean)", r2: -0.05, r2_low: -0.4, r2_high: 0, mae: 2, rmse: 2.6 },
  ],
  importance: [{ feature: "OBESITY", importance_mean: 0.4, importance_sd: 0.02 }],
  predictions: [{ actual: 10, predicted: 11 }],
  warnings: [],
  shared_inputs: "CDC works out all of its county rates from the same survey.",
});

async function run(result: LabModel) {
  vi.mocked(apiPost).mockResolvedValue({ data: result, meta: {} });
  render(<ModelView request={request} variables={["DIABETES", "OBESITY"]} labels={labels} grouped />);
  await userEvent.setup().click(screen.getByRole("button", { name: "Run it" }));
}

describe("ModelView", () => {
  it("leads with the typical score and its range, never one split on its own", async () => {
    await run(model({ r2: 0.53, r2_low: 0.112, r2_high: 0.696 }));
    expect(await screen.findByText(/typically explains 53% of the variation/)).toHaveTextContent(/200 random splits, each hiding different counties.*11% to 70%/);
    expect(screen.getByRole("columnheader", { name: /Middle 95% of splits/ })).toBeInTheDocument();
  });

  it("says so when the model explains nothing", async () => {
    await run(model({ r2: -0.1, r2_low: -0.9, r2_high: 0.35 }));
    expect(await screen.findByText(/typically explains none of the variation/)).toHaveTextContent(/none to 35%/);
  });

  it("explains why guessing the average can score below zero", async () => {
    await run(model({ r2: 0.53, r2_low: 0.112, r2_high: 0.696 }));
    expect(await screen.findByText(/Guessing the average scores below 0/)).toBeInTheDocument();
  });

  it("says the model beat guessing only when it did on every split", async () => {
    await run(model({ r2: 0.58, r2_low: -0.21, r2_high: 0.72 }));
    expect(await screen.findByText(/It beat guessing the average in all 200/)).toBeInTheDocument();
    cleanup();
    await run({ ...model({ r2: 0.53, r2_low: 0.11, r2_high: 0.7 }), lost_to_guessing: 1 });
    expect(await screen.findByText(/typically explains 53%/)).not.toHaveTextContent("beat guessing");
  });

  it("puts the shared-inputs warning with the results", async () => {
    await run(model({ r2: 0.53, r2_low: 0.112, r2_high: 0.696 }));
    expect(await screen.findByRole("note")).toHaveTextContent(/same survey/);
  });
});
