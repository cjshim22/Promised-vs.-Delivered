# Promised vs. Delivered: An Earnings Guidance Research Tool (findings memo)

> Drafted with Claude from the real results (2026-12-01); reviewed and approved by Chris on 2026-12-04.
> Research tool, not investment advice. "Beat / met / missed" always means versus the company's
> **own** prior guidance. No Wall Street consensus data is used.

**Scope.** The method is general; these findings describe this semiconductor sample only and are not claimed for other industries.

**Data.** 25 US chip companies, 224 earnings releases (8-K Item 2.02), Sept 2024 to Nov 2026.
Default view: 177 releases (before-open or after-close, written-rule one-offs left out). Returns
are excess vs. the SMH chip ETF. Brackets are 95% intervals from a company-clustered bootstrap
(10,000 draws, seed 42). The three questions were fixed before the full results were seen.

## Answers

- **Guidance is conservative.** Of 189 scored revenue guides, 80 beat, 108 met, 1 missed. "Met"
  is the normal outcome, not a disappointment.
- **P1, beat vs. met-or-missed: yes, a difference, but probably not the one the question had in
  mind.** Tradeable day-20 excess return, beat minus met-or-missed: **−4.6% [−8.3%, −0.7%]**
  (n = 63 vs 81). It holds vs. SPY and with one-offs included. *Exploratory check:* most of the
  gap is *between* companies (some usually beat, some usually meet). Inside the 13 companies that
  had both a beat and a met-or-missed release with 20 days of prices, the gap is **−1.5% [−5.7%, +3.4%]** (49 vs 39), which is not distinguishable from zero.
  Honest reading: "beat" mostly tells you which company it is, not what follows a given release.
- **P2, guide direction and tone: mixed, and the tone part can't be answered.** Guide up minus
  flat/down (n = 105 vs 65): total day 1 **+2.8% [+0.2%, +5.5%]**, but tradeable day 1
  **−1.9% [−3.6%, −0.4%]**, and day 20 is unclear. So a guide-up moves the stock before the regular
  session opens, then gives some of it back from the open. Only 1 guide-up release had a cautious
  tone, so "does caution weaken a guide-up" is **not enough data**.
- **P3, priced in by the open: mostly yes.** **64% [54%, 73%]** of the day-1 move was already
  in the first tradeable price (n = 177). From the open to day 20, the move in the gap's direction
  averaged **+0.3% [−1.1%, +1.6%]** (n = 169): no sign of continuation or reversal.

With three questions, one interval could exclude zero by chance alone, so treat any single
"significant" result with care.

## Exploratory (not pre-registered)

- **P1 within-company check** (above). Also at tradeable day 1: within −1.2% [−3.1%, +0.6%] vs.
  pooled −2.0% [−3.8%, −0.1%], for 14 companies. The count is 14 here and 13 at day 20 because
  Lattice's (LSCC) only beat is its most recent report (Nov 2026), which does not have 20 trading
  days of prices yet, so Lattice drops out of the day-20 check.
- **Reviewer follow-ups, 2026-12-07** (full detail: [`REVIEW_CHECKS.md`](REVIEW_CHECKS.md)).
  - *How "priced in" is computed:* Σ(gap × sign of the total day-1 move) ÷ Σ|total day-1 move|, a
    ratio of totals. The median single-release ratio gives a similar 61% [52%, 70%].
  - *Beta-adjusted returns* (each stock's own sensitivity to SMH, measured on days −250 to −30):
    P1 becomes −3.6% [−7.3%, +0.6%] (the interval now includes zero), P2 and P3 barely move
    (P3 66% [56%, 75%]). Together with the within-company check, this makes P1 the weakest result.
  - *Surprise vs. the company's own past* (earlier releases only): no link with the day-1 or
    day-20 move (n = 132, 23 companies; slopes +0.01 and −0.09, both intervals wide around zero).
- **Release deep dives** (`docs/deep_dives/`): 7 single releases compared with all others,
  always leaving the release itself out. Illustrations only.
- **Leadership-change case studies** (`docs/LEADERSHIP_CASE_STUDIES.md`): 34 top-officer change
  filings at 19 companies, 27 of them CEO/CFO changes. Each has its own story and several fall on
  an earnings day, so the reactions are confounded. **Case studies, not findings.** Nothing here
  supports a general claim about leadership changes.

## Limitations

- **No consensus estimates.** Results say nothing about beating Wall Street expectations.
- **Small, unusual sample.** One sector, 25 companies, about 2 years, all during the 2024–26 AI
  boom. At most 8 scored guides per company, so no per-company rates (n < 10).
- **Survivorship bias.** Today's company list is applied to past years.
- **Timing.** SEC acceptance time can lag the press release; daily prices hide intraday moves.
- **Benchmark overlap.** NVDA, AVGO and other large names are inside SMH. SPY is shown as a check.
- **AI extraction.** Claude Sonnet 5.5 read every release. Tone is one model's reading of one quote.

*Sources: `docs/PHASE4_ALL_RESULTS.md`, `data/exports/powerbi/headline_results.csv`,
`exploratory_checks.csv`, `docs/METHODOLOGY.md` section 6.*
