# Public data and visuals upgrade: design

## Intent
Make every number on the dashboard real, dated and readable. As of 28 December 2026 the fuel,
FX, forward-curve and futures series are synthetic and stop on 8 June 2026, so Fuel & Margins
opens empty.

Decision: no licensed JKM or Japan power futures source is available, so use public data only.

## Goals
1. JEPX feeds keep working across the January to March part of the fiscal year.
2. Synthetic rows never appear in default views. Missing data reads "no data".
3. Public data replaces samples wherever a public source exists.
4. No misleading charts.

## Non-goals
Licensed feeds, trading-grade daily fuel margins, and the speed work on
`claude/optimization-plan-proposal-l9ldkk`.

## Approaches considered
- **Public only, synthetic hidden (chosen):** honest and free; fuel costs are monthly.
- **Daily JKM from an unofficial quote:** about USD 20.7 versus USD 29.2 for FRED's November
  Asia LNG price. Rejected until the gap is explained.
- **Keep synthetic data with stronger labels:** rejected; the sample USD/JPY is 144.50 against
  an actual rate near 162.

## Phase 1: correctness
- Choose JEPX files by April to March fiscal year in Japan time. Collect spot, intraday and
  baseload separately. Include next year's baseload auctions when that file exists.
- A missing current-year file still fails loudly, keeping the last good data and a warning.
- Quarterly strips: one line per curve date, replacing stacked prices.
- Market Structure: one clearing estimate per block, beside the actual JEPX price.

## Phase 2: public data
| Series | Source | Frequency |
|---|---|---|
| USD/JPY | FRED DEXJPUS | Daily |
| Brent | FRED DCOILBRENTEU | Daily |
| Asia LNG | FRED PNGASJPUSDM | Monthly |
| Australian coal | FRED PCOALAUUSDM | Monthly |
| JEPX nine areas and volumes | Existing spot summary file | Half-hourly |
| JEPX history before April 2025 | Same file, earlier years | Half-hourly |
| Weather forecast | Open-Meteo forecast API | Daily, 16 days |

- Monthly fuel marks need their own validity window; the current limit is four days. Label
  resulting costs as a monthly guide, not a margin.
- Forecast weather is stored and drawn separately from observations.
- Hide synthetic forward and futures curves. Keep baseload auctions and CSV upload.

## Phase 3: visuals
- Overview: daily change, Tokyo-Kansai spread, half-hourly price heatmap.
- Bidding curve: zoom around clearing, with a full-range option.
- Replace two-axis charts with stacked panels.
- Colour-blind-safe fuel palette and tightness scale; area labels outside the plot.

## Left to the builder
Module names, artifact file names, heatmap window and exact palette values. Validate the palette
before shipping.
