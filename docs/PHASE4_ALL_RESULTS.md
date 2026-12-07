# Primary questions: full run (25 companies)

**Main results of the study** (questions locked 2026-11-30 in METHODOLOGY.md). A result is
called clear only if its 95% interval excludes zero; with 3 questions, one could do so by chance.
Research tool, not investment advice:
results describe what historically followed releases like these.

Beat / met / missed is measured against the company's **own** prior guidance, not Wall Street
consensus (we have no consensus data). Returns are excess vs. SMH unless labeled.
95% intervals: company-clustered bootstrap, 10,000 draws, seed 42 (25 companies resampled).
Groups with n < 10 show "not enough data".

Releases: 224 (timing: {'amc': 182, 'bmo': 42}). Major one-offs: 47 under the written rule (METHODOLOGY 4; list in data/review/one_off_review.csv), from 104 candidates Claude flagged.

## Default view: one-offs excluded (n = 177 releases)

### P1. Beat own revenue guide vs. met-or-missed

Scored releases: 152 (beat 66, met 85, missed 1; miss rate 1%). Misses are pooled with met as pre-registered.

| Measure | Beat: n, mean [95% CI], median | Met or missed: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 20 (primary) | 63, -3.2% [-5.7%, -0.7%], -3.8% | 81, +1.5% [-1.3%, +3.9%], +0.6% | -4.6% [-8.3%, -0.7%] (interval excludes zero) |
| Total day 20 | 63, -2.3% [-5.1%, +0.5%], -3.5% | 81, -0.5% [-3.3%, +2.0%], -2.3% | -1.8% [-6.1%, +2.7%] (interval includes zero) |
| Tradeable day 1 | 66, -0.5% [-1.7%, +0.7%], -1.2% | 86, +1.1% [+0.1%, +2.1%], +0.3% | -1.6% [-3.0%, -0.1%] (interval excludes zero) |
| Tradeable day 20 vs SPY (check) | 63, -1.8% [-3.9%, +0.5%], -3.4% | 81, +2.9% [+0.2%, +5.5%], +1.9% | -4.6% [-7.9%, -1.4%] (interval excludes zero) |

Day-1 direction still the same at day 20 (tradeable): beat 62% of 63, met-or-missed 73% of 81 (50% = coin flip).

### P2. Next-quarter guide up vs. flat/down, and cautious tone

Sequential guide direction counts: {'up': 105, 'down': 44, 'flat': 21}.

| Measure | Guide up: n, mean [95% CI], median | Flat or down: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 105, -0.3% [-1.3%, +0.7%], -0.9% | 65, +1.6% [+0.3%, +2.8%], +1.3% | -1.9% [-3.6%, -0.4%] (interval excludes zero) |
| Tradeable day 20 | 100, -1.8% [-4.0%, +0.6%], -3.1% | 62, +0.9% [-1.5%, +3.5%], -0.1% | -2.7% [-5.8%, +0.6%] (interval includes zero) |
| Total day 1 | 105, +0.5% [-1.4%, +2.4%], -0.7% | 65, -2.3% [-4.1%, -0.5%], -3.6% | +2.8% [+0.2%, +5.5%] (interval excludes zero) |

Within guide-up releases, tone counts: {'confident': 97, 'neutral': 7, 'cautious': 1}.

| Measure | Cautious: n, mean [95% CI], median | Not cautious: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 1, not enough data, – | 104, -0.3% [-1.3%, +0.7%], -0.9% | not enough data |
| Tradeable day 20 | 1, not enough data, – | 99, -1.7% [-3.9%, +0.7%], -3.0% | not enough data |

### P3. Already priced in

- Share of the day-1 total move already in the opening price: **+64.2% [+54.0%, +72.8%]** (n = 177).
- Typical size: opening gap 5% vs. tradeable day-1 move 4% (medians, ignoring direction).
- From the open to day 20, average move in the gap's direction: **+0.3% [-1.1%, +1.6%]** (n = 169; positive = continued, negative = reversed). Same direction 49% of the time.

## Robustness check: one-offs included (n = 224 releases)

### P1. Beat own revenue guide vs. met-or-missed

Scored releases: 189 (beat 80, met 108, missed 1; miss rate 1%). Misses are pooled with met as pre-registered.

| Measure | Beat: n, mean [95% CI], median | Met or missed: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 20 (primary) | 75, -2.5% [-4.8%, -0.0%], -3.6% | 103, +1.5% [-1.0%, +3.8%], +0.7% | -4.0% [-7.6%, -0.3%] (interval excludes zero) |
| Total day 20 | 75, -1.5% [-4.3%, +1.6%], -2.8% | 103, +0.5% [-2.6%, +3.3%], -2.3% | -2.0% [-6.8%, +3.0%] (interval includes zero) |
| Tradeable day 1 | 80, -0.8% [-1.8%, +0.4%], -1.6% | 109, +0.8% [-0.2%, +2.0%], +0.4% | -1.6% [-3.0%, -0.2%] (interval excludes zero) |
| Tradeable day 20 vs SPY (check) | 75, -1.2% [-3.1%, +0.9%], -3.4% | 103, +3.0% [+0.4%, +5.6%], +1.0% | -4.2% [-7.7%, -0.9%] (interval excludes zero) |

Day-1 direction still the same at day 20 (tradeable): beat 67% of 75, met-or-missed 66% of 103 (50% = coin flip).

### P2. Next-quarter guide up vs. flat/down, and cautious tone

Sequential guide direction counts: {'up': 134, 'down': 55, 'flat': 24}.

| Measure | Guide up: n, mean [95% CI], median | Flat or down: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 134, -0.3% [-1.2%, +0.6%], -1.0% | 79, +1.1% [-0.2%, +2.3%], +1.0% | -1.4% [-2.9%, +0.1%] (interval includes zero) |
| Tradeable day 20 | 126, -1.0% [-3.0%, +1.3%], -2.7% | 76, +1.2% [-1.0%, +3.5%], +0.4% | -2.2% [-5.3%, +0.9%] (interval includes zero) |
| Total day 1 | 134, +0.7% [-0.7%, +2.2%], -1.2% | 79, -2.7% [-4.5%, -1.0%], -1.6% | +3.4% [+1.1%, +5.8%] (interval excludes zero) |

Within guide-up releases, tone counts: {'confident': 121, 'neutral': 11, 'cautious': 2}.

| Measure | Cautious: n, mean [95% CI], median | Not cautious: n, mean [95% CI], median | Difference [95% CI] |
|---|---|---|---|
| Tradeable day 1 | 2, not enough data, – | 132, -0.3% [-1.2%, +0.7%], -1.0% | not enough data |
| Tradeable day 20 | 2, not enough data, – | 124, -0.8% [-2.8%, +1.4%], -2.3% | not enough data |

### P3. Already priced in

- Share of the day-1 total move already in the opening price: **+65.5% [+57.7%, +72.6%]** (n = 224).
- Typical size: opening gap 5% vs. tradeable day-1 move 4% (medians, ignoring direction).
- From the open to day 20, average move in the gap's direction: **+0.1% [-1.2%, +1.5%]** (n = 212; positive = continued, negative = reversed). Same direction 49% of the time.

## Exploratory: revenue-guide track record by company (not a primary question)

| Company | Guides scored | Beat | Met | Missed |
|---|---|---|---|---|
| NVDA | 8 | 8 | 0 | 0 |
| MPWR | 8 | 8 | 0 | 0 |
| AVGO | 8 | 7 | 1 | 0 |
| AMD | 8 | 6 | 2 | 0 |
| MU | 8 | 6 | 2 | 0 |
| MCHP | 8 | 5 | 3 | 0 |
| ADI | 8 | 4 | 4 | 0 |
| AMKR | 8 | 4 | 4 | 0 |
| CRUS | 8 | 4 | 4 | 0 |
| TXN | 8 | 4 | 4 | 0 |
| SWKS | 8 | 4 | 4 | 0 |
| ENTG | 8 | 4 | 3 | 1 |
| INTC | 8 | 4 | 4 | 0 |
| TER | 8 | 4 | 4 | 0 |
| DIOD | 8 | 3 | 5 | 0 |
| QCOM | 8 | 2 | 6 | 0 |
| LSCC | 8 | 2 | 6 | 0 |
| RMBS | 1 | 1 | 0 | 0 |
| AMAT | 8 | 0 | 8 | 0 |
| LRCX | 8 | 0 | 8 | 0 |
| KLAC | 8 | 0 | 8 | 0 |
| MRVL | 7 | 0 | 7 | 0 |
| ON | 8 | 0 | 8 | 0 |
| NXPI | 8 | 0 | 8 | 0 |
| SLAB | 5 | 0 | 5 | 0 |

With 3 primary questions, one interval could exclude zero by chance alone.
