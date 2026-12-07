# Reviewer follow-up checks (EXPLORATORY)

Added 2026-12-07 after an outside review. The three pre-registered questions (P1-P3) and their
answers are unchanged; everything here is exploratory. Intervals: 95%, company-clustered
bootstrap, 10,000 draws, seed 42. Default view unless stated.

## 1. How "64% already in the opening price" is computed

For each release: gap = total day-1 excess return minus tradeable day-1 excess return (the part
of the move that happened between the last close and the first open). The published number is

    share = sum over releases of (gap x sign of total day-1 move) / sum of |total day-1 move|

This is already a ratio of totals, not an average of per-release ratios. Single-release ratios
are unstable: 10 of 177 releases moved less than 0.5% in total, and single ratios range from -75.9 to 73.3.

| Formula | Estimate [95% interval] |
|---|---|
| Published: aligned gaps / sizes of total moves | +64.2% [+54.0%, +72.8%] |
| Total gaps / total day-1 moves (signs kept) | +198.1% [-1073.0%, +1345.3%] |
| Median of single-release ratios | +61.3% [+52.1%, +70.4%] |

Signed sums: gaps -188.7%, day-1 moves -95.3% (added over 177 releases). Because positive and negative moves cancel, the signed version divides by a small number and is the least reliable. The published, aligned version is the most reliable: it weights each release by how big its move was and cannot be dominated by near-zero moves.

## 2. Surprise compared with the company's own track record

Relative surprise = this release's revenue result vs. the middle of its promise, minus the average
of the same company's earlier results (earlier releases only, so no look-ahead; a company's first
scored release has no earlier average and is left out). n = 132 releases, 23 companies.

| Return | n | Slope (return per 1 point of relative surprise) | Correlation |
|---|---|---|---|
| Tradeable day 1 | 132 | +0.01 [-0.25, +0.21] | +0.01 [-0.14, +0.15] |
| Tradeable day 20 | 124 | -0.09 [-0.66, +0.75] | -0.03 [-0.18, +0.20] |

A slope of +1.0 would mean a release 1% above its usual surprise moved the stock 1% more.

## 3. Robustness: beta-adjusted excess returns

Excess return = stock return - beta x SMH return over the same window. Beta is estimated per release from daily returns 250 to 30 trading days before day 0 (at least 120 days). Betas: median 1.03, range 0.01 to 1.67, 224 of 224 releases.

| Result | Current (stock - SMH) | Beta-adjusted |
|---|---|---|
| P1 beat minus met/missed, tradeable day 20 | -4.6% [-8.3%, -0.7%] (interval excludes zero) | -3.6% [-7.3%, +0.6%] (interval includes zero) |
| P2 guide up minus flat/down, tradeable day 1 | -1.9% [-3.6%, -0.4%] (interval excludes zero) | -1.6% [-3.2%, -0.2%] (interval excludes zero) |
| P2 guide up minus flat/down, total day 1 | +2.8% [+0.2%, +5.5%] (interval excludes zero) | +3.1% [+0.7%, +5.8%] (interval excludes zero) |
| P3 share already in the opening price | +64.2% [+54.0%, +72.8%] (n = 177) | +66.2% [+56.0%, +74.9%] (n = 177) |
| P3 open to day 20, in the gap's direction | +0.3% [-1.1%, +1.6%] (n = 169) | +0.4% [-1.2%, +1.9%] (n = 169) |

## 4. Why 14 companies at day 1 but 13 at day 20

The within-company check keeps only companies with at least one beat AND one met-or-missed release.
Day-20 returns exist only once 20 trading days have passed, so the most recent releases drop out at
day 20. That removes the only beat (or only met) release for: LSCC.
Day 1: 14 companies; day 20: 13 companies.

## 5. Sample funnel

| Releases | Step |
|---|---|
| 224 | earnings releases found in SEC filings (8-K Item 2.02), Sept 2024 to Nov 2026 |
| 177 | default view: releases with a major one-off (for example a merger or a charge, under a written rule) left out |
| 152 | have a revenue promise from the quarter before to score (beat / met / missed) |
| 144 | also have 20 trading days of prices after the release (used for the main beat-vs-met test) |

Separately, 189 revenue promises were scored in total (all releases, before the default-view filters).
