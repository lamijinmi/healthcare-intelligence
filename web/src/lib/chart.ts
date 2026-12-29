/** Chart colors (JS mirror of globals.css; Recharts needs concrete values). The place in focus is
 *  dark pink, the United States is black, everything else is gray. */
export const chart = {
  focus: "#a8124a",
  reference: "#000000",
  context: "#8a8a8a",
  grid: "#e2e2e2",
  axis: "#000000",
  text: "#4d4d4d",
  band: "rgba(168, 18, 74, 0.16)",
  bandReference: "rgba(0, 0, 0, 0.12)",
  sequential: ["#fde7ee", "#fbcfdd", "#f7b0c8", "#ef8caf", "#e06492", "#c73f75", "#a8235b", "#7f1243", "#500726"],
  status: { good: "#1f6b2a", critical: "#a5320a", missing: "#d0d0d0" },
} as const;

/** Black or white, whichever reads better on an opaque rgb background (always at least 4.5:1). */
export function textOn([r, g, b]: [number, number, number]): "#000000" | "#ffffff" {
  const [R, G, B] = [r, g, b].map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)) as [number, number, number];
  return 0.2126 * R + 0.7152 * G + 0.0722 * B > 0.179 ? "#000000" : "#ffffff";
}

/** Quantize a value into the sequential ramp using the domain's quantiles (robust to outliers). */
export function quantileScale(values: number[], ramp: readonly string[] = chart.sequential) {
  const sorted = values.filter(Number.isFinite).sort((a, b) => a - b);
  const bins = ramp.length;
  const breaks: number[] = [];
  for (let i = 1; i < bins; i += 1) {
    const idx = Math.min(sorted.length - 1, Math.floor((i / bins) * sorted.length));
    breaks.push(sorted[idx] ?? 0);
  }
  const color = (value: number | null | undefined): string => {
    if (typeof value !== "number" || !Number.isFinite(value)) return chart.status.missing;
    let i = 0;
    while (i < breaks.length && value >= (breaks[i] ?? Infinity)) i += 1;
    return ramp[i] ?? ramp[ramp.length - 1] ?? chart.focus;
  };
  return { color, breaks, min: sorted[0], max: sorted[sorted.length - 1] };
}

export const statusTone: Record<string, "good" | "critical" | "neutral" | "missing"> = {
  "Better Than the National Rate": "good",
  "Better Than the National Value": "good",
  "Better than the National Value": "good",
  "Better than expected": "good",
  "Worse Than the National Rate": "critical",
  "Worse Than the National Value": "critical",
  "Worse than the National Value": "critical",
  "Worse than expected": "critical",
  "No Different Than the National Rate": "neutral",
  "No Different Than the National Value": "neutral",
  "No Different than the National Value": "neutral",
  "No Different than expected": "neutral",
};
