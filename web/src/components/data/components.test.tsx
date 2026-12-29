import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { BarList } from "@/components/charts/simple";
import { Chips, Segmented } from "@/components/ui/controls";
import { apiGet } from "@/lib/api";

import { CountyLabel, FactsLabel } from "./facts-label";
import { EmptyState, ExportButtons, Figure } from "./panel";
import { CiWhisker, Metric, SourceLabel, StatusBadge, TrialStatus } from "./record";
import { DataTable } from "./table";

vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  downloadExport: vi.fn().mockResolvedValue(undefined),
  apiGet: vi.fn(),
}));

const rows = [
  { id: "a", name: "Peachtree", score: 11.2 },
  { id: "b", name: "Savannah", score: null },
  { id: "c", name: "Augusta", score: 13.9 },
];
const columns = [
  { key: "name", header: "Hospital" },
  { key: "score", header: "Score", numeric: true },
];

const bodyNames = () =>
  within(screen.getAllByRole("rowgroup")[1] as HTMLElement)
    .getAllByRole("row")
    .map((r) => within(r).getAllByRole("cell")[0]?.textContent);

describe("DataTable", () => {
  it("sorts by a header button and reflects it in aria-sort", async () => {
    const user = userEvent.setup();
    render(<DataTable caption="Hospitals" rows={rows} columns={columns} rowKey={(r) => r.id} />);
    const header = screen.getByRole("columnheader", { name: /Score/ });
    expect(header).toHaveAttribute("aria-sort", "none");
    await user.click(within(header).getByRole("button"));
    expect(header).toHaveAttribute("aria-sort", "ascending");
    expect(bodyNames()).toEqual(["Peachtree", "Augusta", "Savannah"]);
    await user.click(within(header).getByRole("button"));
    expect(header).toHaveAttribute("aria-sort", "descending");
    // Missing values stay last in both directions.
    expect(bodyNames()).toEqual(["Augusta", "Peachtree", "Savannah"]);
  });

  it("renders missing cells as an em dash and selects rows with a keyboard-reachable button", async () => {
    const user = userEvent.setup();
    const onSelect = vi.fn();
    render(<DataTable caption="Hospitals" rows={rows} columns={columns} rowKey={(r) => r.id} onRowSelect={onSelect} />);
    expect(screen.getByText("—")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Augusta" }));
    expect(onSelect).toHaveBeenCalledWith(rows[2]);
  });

  it("only shows the paging footer when rows are hidden", () => {
    const { unmount } = render(<DataTable caption="T" rows={rows} columns={columns} pageSize={5} />);
    expect(screen.queryByText(/Showing/)).not.toBeInTheDocument();
    unmount();
    render(<DataTable caption="T" rows={rows} columns={columns} pageSize={2} />);
    expect(screen.getByText("Showing 2 of 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Show more" })).toBeInTheDocument();
  });
});

describe("records", () => {
  it("pairs status colour with an icon and a text label", () => {
    render(<StatusBadge tone="critical">Worse than national</StatusBadge>);
    const badge = screen.getByText("Worse than national");
    expect(badge.querySelector("svg")).not.toBeNull();
  });

  it("maps trial statuses to tones and keeps the sponsor label", () => {
    render(<TrialStatus status="RECRUITING" label="Recruiting" />);
    expect(screen.getByText("Recruiting")).toBeInTheDocument();
  });

  it("describes a confidence interval for assistive technology", () => {
    render(<CiWhisker value={11.5} low={10.7} high={12.3} domain={[9, 13]} label="Diabetes" />);
    expect(screen.getByRole("img", { name: "Diabetes: estimate 11.5, 95% confidence interval 10.7 to 12.3" })).toBeInTheDocument();
  });

  it("renders a metric with its detail", () => {
    render(<Metric label="Hospitals" value="96" detail="of 149 in Georgia" />);
    expect(screen.getByText("96")).toBeInTheDocument();
    expect(screen.getByText("of 149 in Georgia")).toBeInTheDocument();
  });

  it("allows block content in source notes without invalid nesting", () => {
    const { container } = render(
      <SourceLabel
        note={
          <ul>
            <li>Ecological association</li>
          </ul>
        }
      />,
    );
    expect(container.querySelector("p ul")).toBeNull();
    expect(screen.getByText("Ecological association")).toBeInTheDocument();
  });
});

describe("FactsLabel", () => {
  it("reads as a table of facts with a percent of the U.S. figure, blank when there is none", () => {
    render(
      <FactsLabel
        place="Randolph, GA"
        headline={{ intro: "Adults with diagnosed", label: "Diabetes", value: "18.9%" }}
        rows={[
          { label: "Smoking", value: "18.0%", ofUs: 155.17 },
          { label: "Obesity", value: "not published", ofUs: null },
        ]}
      />,
    );
    const label = screen.getByRole("region", { name: "Health Facts: Randolph, GA" });
    const smoking = within(label).getByRole("row", { name: /Smoking 18.0%/ });
    expect(within(smoking).getByRole("cell")).toHaveTextContent("155%");
    expect(within(within(label).getByRole("row", { name: /Obesity not published/ })).getByRole("cell")).toBeEmptyDOMElement();
  });
});

describe("panels", () => {
  it("warns that exploratory output shows no cause, and only there", () => {
    render(
      <>
        <Figure title="Correlation" exploratory>
          <p>grid</p>
        </Figure>
        <Figure title="Summary">
          <p>table</p>
        </Figure>
      </>,
    );
    expect(screen.getAllByText(/shows a pattern, not a cause/)).toHaveLength(1);
  });

  it("toggles a figure between chart and table views", async () => {
    const user = userEvent.setup();
    render(
      <Figure title="Trend" table={{ columns, rows }}>
        <p>chart body</p>
      </Figure>,
    );
    expect(screen.getByText("chart body")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Table/ }));
    expect(screen.queryByText("chart body")).not.toBeInTheDocument();
    expect(screen.getByRole("table")).toBeInTheDocument();
  });

  it("exports through the API with the requested format", async () => {
    const user = userEvent.setup();
    const { downloadExport } = await import("@/lib/api");
    const request = () => ({ filename: "x", columns: [{ key: "a", label: "A" }], rows: [{ a: 1 }], dataset_keys: [] });
    render(<ExportButtons request={request} />);
    await user.click(screen.getByRole("button", { name: /CSV/ }));
    expect(downloadExport).toHaveBeenCalledWith("csv", request());
  });

  it("gives empty states a title and next step", () => {
    render(<EmptyState title="No studies match these filters">Clear the filters.</EmptyState>);
    expect(screen.getByText("No studies match these filters")).toBeInTheDocument();
  });
});

describe("controls", () => {
  it("labels segmented controls by a valid id even when the label has spaces", () => {
    render(<Segmented label="Payment basis" value="a" onChange={() => {}} options={[{ value: "a", label: "Standardized" }, { value: "b", label: "Actual" }]} />);
    // Radix renders a single-select toggle group as a radiogroup.
    const group = screen.getByRole("radiogroup", { name: "Payment basis" });
    expect(group.getAttribute("aria-labelledby")).not.toMatch(/\s/);
  });

  it("toggles chips independently", async () => {
    const user = userEvent.setup();
    const onChange = vi.fn();
    render(<Chips label="Status" value={["RECRUITING"]} onChange={onChange} options={[{ value: "RECRUITING", label: "Recruiting" }, { value: "COMPLETED", label: "Completed" }]} />);
    await user.click(screen.getByRole("button", { name: /Completed/ }));
    expect(onChange).toHaveBeenCalledWith(["RECRUITING", "COMPLETED"]);
  });
});

describe("BarList", () => {
  it("gives every row the same columns, so a shorter number can't stretch its bar", () => {
    render(<BarList label="Rates" rows={[{ id: "a", label: "Bryan", value: 10 }, { id: "b", label: "Forsyth", value: 9.9 }]} />);
    const list = screen.getByRole("list", { name: "Rates" });
    expect(list.style.gridTemplateColumns).toContain("1fr");
    for (const row of within(list).getAllByRole("listitem")) {
      expect(row).toHaveClass("grid-cols-subgrid");
      expect(row.style.gridTemplateColumns).toBe("");
    }
  });
});

describe("CountyLabel", () => {
  it("shows the actual share of adults, because that is what its headline says", async () => {
    vi.mocked(apiGet).mockResolvedValue({ data: [{ measure_id: "DIABETES", value: 24.9, low_ci: 21.9, high_ci: 27.8, us_value: 12, year: 2023 }], meta: {} });
    render(<CountyLabel fips="13243" place="Randolph, GA" population={6425} />);
    expect(await screen.findByText("24.9%")).toBeInTheDocument();
    expect(apiGet).toHaveBeenCalledWith("/api/places/profile", { county_fips: "13243", value_type: "CrdPrv" }, expect.anything());
    expect(screen.getByText(/aren.t adjusted for age/)).toBeInTheDocument();
  });

  const row = (measure_id: string, year: number) => ({ measure_id, value: 20, low_ci: 18, high_ci: 22, us_value: 12, year });

  it("names the measures that come from an earlier year", async () => {
    vi.mocked(apiGet).mockResolvedValue({ data: [row("DIABETES", 2023), row("OBESITY", 2023), row("SLEEP", 2022), row("TEETHLOST", 2022)], meta: {} });
    render(<CountyLabel fips="13113" place="Fayette, GA" population={123351} />);
    expect(await screen.findByText(/estimates for 2023, or 2022 for short sleep and lost all teeth \(65\+\)\./)).toBeInTheDocument();
  });

  it("gives the right year where CDC published only the older measures", async () => {
    vi.mocked(apiGet).mockResolvedValue({ data: [row("SLEEP", 2022), row("TEETHLOST", 2022)], meta: {} });
    render(<CountyLabel fips="21067" place="Fayette, KY" population={320000} />);
    expect(await screen.findByText(/estimates for 2022\./)).toBeInTheDocument();
  });
});
