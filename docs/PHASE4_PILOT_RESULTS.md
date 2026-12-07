# Phase 4: pilot results (8 companies)

**PILOT: 8 companies, not a finding.** These numbers test the pipeline and give a first look.
They must not be used to change the locked questions. Research tool, not investment advice:
results describe what historically followed releases like these.

Beat / met / missed is measured against the company's **own** prior guidance, not Wall Street
consensus (we have no consensus data). Returns are excess vs. SMH unless labeled.
95% intervals: company-clustered bootstrap, 10,000 draws, seed 42. With only 8 companies the
intervals are wide on purpose. Groups with n < 10 show "not enough data".

Releases: 72 (timing: {'amc': 72}). Major one-offs: 18 under the written rule (METHODOLOGY 4; list in data/review/one_off_review.csv), from 34 candidates Claude flagged.

## Default view: one-offs excluded (n = 54 releases)

### P1. Beat own revenue guide vs. met-or-missed

Scored releases: 49 (beat 26, met 23, missed 0; miss rate 0%). Misses are pooled with met as pre-registered.

| Measure | Beat: n, mean [95% CI], median | Met or missed: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 20 (primary) | 25, -4.2% [-8.3%, +0.5%], -5.4% | 22, +2.8% [-0.1%, +5.2%], +0.8% | -7.0% [-12.1%, -1.5%] (interval excludes zero) |
| Total day 20 | 25, -2.3% [-6.8%, +2.5%], -4.5% | 22, +0.4% [-5.3%, +2.3%], -1.1% | -2.7% [-8.7%, +5.6%] (interval includes zero) |
| Tradeable day 1 | 26, -0.4% [-2.0%, +1.0%], -0.9% | 23, +0.6% [-0.8%, +1.6%], -0.1% | -1.0% [-2.7%, +0.6%] (interval includes zero) |
| Tradeable day 20 vs SPY (check) | 25, -1.7% [-5.1%, +3.0%], -5.9% | 22, +3.3% [-0.3%, +5.6%], +2.9% | -5.0% [-10.3%, +0.8%] (interval includes zero) |

Day-1 direction still the same at day 20 (tradeable): beat 64% of 25, met-or-missed 68% of 22 (50% = coin flip).

### P2. Next-quarter guide up vs. flat/down, and cautious tone

Sequential guide direction counts: {'up': 39, 'down': 9, 'flat': 6}.

| Measure | Guide up: n, mean [95% CI], median | Flat or down: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 39, -0.9% [-2.1%, +0.4%], -1.1% | 15, +2.1% [-1.2%, +4.9%], +2.0% | -3.0% [-6.6%, +0.8%] (interval includes zero) |
| Tradeable day 20 | 37, -3.4% [-7.0%, -0.1%], -3.3% | 15, +3.0% [-5.1%, +8.8%], +2.4% | -6.4% [-12.8%, -0.1%] (interval excludes zero) |
| Total day 1 | 39, +1.1% [-0.1%, +2.6%], -0.3% | 15, -3.7% [-9.4%, +0.7%], -4.6% | +4.8% [-0.3%, +10.9%] (interval includes zero) |

Within guide-up releases, tone counts: {'confident': 36, 'neutral': 3}.

| Measure | Cautious: n, mean [95% CI], median | Not cautious: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 0, not enough data, – | 39, -0.9% [-2.1%, +0.4%], -1.1% | not enough data |
| Tradeable day 20 | 0, not enough data, – | 37, -3.4% [-7.0%, -0.1%], -3.3% | not enough data |

### P3. Already priced in

- Share of the day-1 total move already in the opening price: **+71.5% [+55.6%, +83.5%]** (n = 54).
- Typical size: opening gap 5% vs. tradeable day-1 move 2% (medians, ignoring direction).
- From the open to day 20, average move in the gap's direction: **-0.1% [-2.9%, +2.4%]** (n = 52; positive = continued, negative = reversed). Same direction 50% of the time.

## Robustness check: one-offs included (n = 72 releases)

### P1. Beat own revenue guide vs. met-or-missed

Scored releases: 64 (beat 36, met 28, missed 0; miss rate 0%). Misses are pooled with met as pre-registered.

| Measure | Beat: n, mean [95% CI], median | Met or missed: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 20 (primary) | 33, -2.7% [-6.3%, +2.5%], -5.2% | 26, +2.2% [-0.4%, +4.3%], +0.3% | -4.9% [-9.7%, +0.9%] (interval includes zero) |
| Total day 20 | 33, -0.5% [-4.8%, +5.8%], -4.2% | 26, -0.8% [-6.0%, +1.7%], -3.8% | +0.2% [-6.0%, +8.9%] (interval includes zero) |
| Tradeable day 1 | 36, -1.0% [-2.3%, +0.5%], -1.5% | 28, +0.1% [-1.8%, +1.3%], -0.1% | -1.1% [-2.8%, +0.9%] (interval includes zero) |
| Tradeable day 20 vs SPY (check) | 33, -0.3% [-3.7%, +4.1%], -5.2% | 26, +2.8% [-0.5%, +5.1%], +0.4% | -3.2% [-8.0%, +2.0%] (interval includes zero) |

Day-1 direction still the same at day 20 (tradeable): beat 70% of 33, met-or-missed 62% of 26 (50% = coin flip).

### P2. Next-quarter guide up vs. flat/down, and cautious tone

Sequential guide direction counts: {'up': 51, 'down': 14, 'flat': 7}.

| Measure | Guide up: n, mean [95% CI], median | Flat or down: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 51, -1.1% [-2.0%, +0.1%], -1.4% | 21, +0.5% [-2.3%, +4.0%], +0.2% | -1.6% [-5.4%, +1.3%] (interval includes zero) |
| Tradeable day 20 | 47, -2.4% [-5.5%, +1.5%], -3.0% | 20, +1.8% [-4.0%, +6.9%], -0.1% | -4.2% [-10.2%, +1.5%] (interval includes zero) |
| Total day 1 | 51, +0.7% [-0.6%, +2.2%], -0.6% | 21, -5.2% [-9.1%, -0.6%], -4.6% | +5.9% [+1.0%, +10.2%] (interval excludes zero) |

Within guide-up releases, tone counts: {'confident': 46, 'neutral': 5}.

| Measure | Cautious: n, mean [95% CI], median | Not cautious: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 0, not enough data, – | 51, -1.1% [-2.0%, +0.1%], -1.4% | not enough data |
| Tradeable day 20 | 0, not enough data, – | 47, -2.4% [-5.5%, +1.5%], -3.0% | not enough data |

### P3. Already priced in

- Share of the day-1 total move already in the opening price: **+71.2% [+57.7%, +81.2%]** (n = 72).
- Typical size: opening gap 5% vs. tradeable day-1 move 2% (medians, ignoring direction).
- From the open to day 20, average move in the gap's direction: **+0.9% [-1.6%, +3.4%]** (n = 67; positive = continued, negative = reversed). Same direction 52% of the time.

## Exploratory: revenue-guide track record by company (not a primary question)

| Company | Guides scored | Beat | Met | Missed |
|---|---|---|---|---|
| NVDA | 8 | 8 | 0 | 0 |
| MPWR | 8 | 8 | 0 | 0 |
| AMD | 8 | 6 | 2 | 0 |
| MU | 8 | 6 | 2 | 0 |
| INTC | 8 | 4 | 4 | 0 |
| TXN | 8 | 4 | 4 | 0 |
| LRCX | 8 | 0 | 8 | 0 |
| AMAT | 8 | 0 | 8 | 0 |

With 3 primary questions, one interval could exclude zero by chance alone.
