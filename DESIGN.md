# Healthcare Intelligence design system: Health Facts

The app follows the rules of the U.S. nutrition label. People already know how to read one: a big name, a few
heavy bars, a value, and a percentage that says whether the value is high. Here the food is a county, and
"% Daily Value" becomes "% of U.S.*". The asterisk always leads to a footnote.

Tokens live in `web/src/app/globals.css`. `web/src/lib/chart.ts` repeats the chart colors because Recharts
needs concrete values, so change both together.

## 1. Rules

1. **Bars and hairlines do the work of boxes.** 12px bar, 6px bar, 1px rule. No cards, shadows, gradients or
   rounded corners. Dots in dot plots are the only circles.
2. **One typeface.** Public Sans, from regular to black. Weight and size carry the hierarchy.
3. **Pink is the package.** It fills the landing hero and the navigation. Data sits on white.
4. **Every number has something to compare it with:** the U.S. figure, a rank, or a likely range.
5. **Sources and caveats are footnotes,** set small, directly under the thing they qualify.
6. **No small label above a heading.** If a heading needs explaining, write one plain sentence below it.

## 2. Color

| Token | Value | Use | Contrast |
|---|---|---|---|
| `ink`, `text`, `rule` | `#000000` | Text, bars, rules, selected controls | 21.0 on white, 10.2 on pink |
| `page` | `#ffffff` | Every data surface | |
| `text-muted` | `#4d4d4d` | Footnotes, units, secondary columns | 8.5 on white, 7.3 on soft pink |
| `pink` | `#f59ab5` | Landing hero, navigation, text selection | |
| `pink-soft` | `#fdeaf0` | Hover, empty states | |
| `accent` | `#a8124a` | Link hover, focus ring, the place in focus on a chart | 7.4 on white |
| `good` | `#1f6b2a` | Status, on `#e4f3e5` | 5.7 |
| `caution` | `#7a5000` | Exploratory notes, status, on `#fbf0d6` | 6.2 |
| `critical` | `#a5320a` | Errors, status, on `#fce8df` | 5.8 |

On pink, use black for text and focus rings. `accent` on `pink` is only 3.6:1.

**To change the package color,** edit `--color-pink` and `--color-pink-soft`. Black text needs at least 4.5:1 on
the new color. If the new color isn't a pink, `accent` and the map ramp in `chart.ts` should move with it.

## 3. Type

| Role | Size and weight |
|---|---|
| Landing headline | `clamp(2.75rem, 5.6vw, 4.75rem)`, black, line height 0.94 |
| "Health Facts" | `17.2cqw`, black, so it spans the label at any width |
| Page title | 2.375rem, black |
| Section heading | 1.625rem, black |
| Figure heading | 17px, black |
| Label headline value | 44px, black |
| Body, table, footnote | 1rem, 0.875rem, 0.8125rem |

Columns of numbers use tabular figures (`.tabular`).

## 4. Components (`web/src/components`)

| Component | What it does |
|---|---|
| `data/facts-label.tsx` | `FactsLabel` is the signature element. `CountyLabel` fills one from a county profile. |
| `data/standing-label.tsx` | One county on one measure, beside the map: rate, likely range, rank in the state, place nationwide |
| `data/record.tsx` | `Metric` rows, source footnotes, status tags |
| `data/panel.tsx` | `Section` (bar and heading), `Figure` (hairline, title, notes, table view), loading, empty and error states |
| `data/table.tsx` | Sortable table with a "Show more" control |
| `ui/controls.tsx` | Select, toggles, tabs, side panel, modal, collapsible notes |
| `ui/button.tsx` | `primary` (black, one per task), `outline`, `ghost` |
| `charts/*` | Maps, county barcode, trend, bars, dot plots |
| `shell/*` | Pink navigation, top bar, search |

Use a `FactsLabel` only for a place. Lists of studies, hospitals and datasets are plain ruled rows.

## 5. Charts

- The place in focus is dark pink, the United States is black, and everything else is gray.
- Maps use a nine-step pink ramp with the same number of places in each shade. Missing values are gray and counted in
  the legend. A count of zero is a value, not a gap.
- The selected place is outlined in black with a white halo, drawn last so neighbors can't cover it.
- One y-axis per chart. Show the 95% range wherever the source publishes one.
- Text on a colored cell is black or white, whichever contrasts more (`textOn`).
- Correlations and models carry the line "Exploratory: shows a pattern, not a cause."

## 6. Loading and refreshing

`useApi` only returns data that belongs to the key asked for. A new key shows a loading state, never the old
numbers under a new name. After a refresh or a repeated search, the same key keeps its data on screen while it reloads.

Each screen lists the datasets it can't do without in `nav.ts`. Until those are downloaded, `NeedsData` names the missing ones
and points to Refresh, so blanks never read as "CDC published nothing".

## 7. Accessibility

Target: WCAG 2.2 AA. It has not had an independent audit or a screen-reader pass.

- A 3px focus ring on every control. Closing a panel, dialog or search returns focus to whatever opened it
  (`useReturnFocus`).
- A control's accessible name contains its visible text.
- Charts have a text summary, a table view, or both. Status always has an icon and a word.
- `prefers-reduced-motion` turns off the panel and loading animations.

## 8. Small screens

- The navigation becomes a menu below `lg`. Search becomes an icon on phones.
- Labels sit side by side down to tablets and stack on phones. The headline moves beside them only from `xl`; below that it gets squeezed. Wide tables scroll inside their own area.
- `scripts/capture_web_screenshots.py` checks 1440, 1024, 834 and 390px for horizontal overflow.

## 9. Words

- Say it the way you'd tell a neighbor. "Adults with diagnosed diabetes", "Hospitals are matched by CMS number".
- Buttons name the action: "Search ClinicalTrials.gov", "Start refresh".
- If two estimates overlap, say the gap may not be real.
- Use "points" for differences between percentages. Write "likely range" before "95% CI".
- Keep it plain. No slogans, and no words that praise the product.
- Errors say what happened and what to do next.
- Independent cities are marked "(city)", so Baltimore city and Baltimore County stay distinct.

## 10. Known gaps

- Light theme only.
- Asking questions about the data works in the API and the Streamlit version, but has no web screen.
- Trial maps count studies per state and don't plot individual sites.
