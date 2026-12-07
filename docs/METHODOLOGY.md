# Methodology (LOCKED 2026-11-30)

Status: **locked 2026-11-30.** Chris approved the definitions and all three primary questions
(P1–P3) on 2026-11-30. Any later change is logged in `CHANGELOG.md` with the reason. Honest note:
the pilot reaction table (no guidance data, so nothing about P1 or P2) had already been looked at
before locking; the P3 pilot preview is labeled pilot and does not count as a finding. Locking first is what makes this "pre-registered": it stops
us from hunting through slices until something looks significant and calling that the finding.

This is a research tool, not investment advice. Results describe what historically followed
releases of a given kind.

---

## 1. Data and unit of analysis

- **Universe:** ~25 US-listed semiconductor companies (list in `config.py`), pilot of 8 first.
- **Releases:** earnings press releases attached to 8-K filings with Item 2.02, last 9 fiscal
  quarters per company (8 analyzed + 1 earlier so its guidance can be scored). ~200 releases.
- **Unit of analysis:** one earnings release.
- **Benchmark:** excess return = stock return − **SMH** return over the same window (main);
  stock − **SPY** (secondary).
- **No consensus estimates.** "Beat / met / missed" is always versus the company's **own**
  prior guidance, never versus Wall Street expectations.

## 2. Key definitions

| Term | Definition |
|---|---|
| Release time | SEC acceptance timestamp, converted to America/New_York |
| BMO | Accepted before 9:30 on a trading day. Day 0 = that trading day |
| AMC | Accepted at or after 16:00 (or on a non-trading day). Day 0 = next trading day |
| During market | Accepted 9:30–16:00. Flagged; reported separately, not pooled by default |
| Total reaction | Last close before the release → close on day 0, 1, 5, 20 |
| Tradeable reaction | First market open after the release → close on day 0, 1, 5, 20 |
| Already priced in | Total minus tradeable (the overnight/pre-open gap) |
| Persistence | Sign of day-1 excess return still the same at day 20 |
| Beat / met / missed | Actual above / within / below the prior next-quarter guided range, same metric, same GAAP/non-GAAP basis. Point guides use the tolerance in `config.py` (proposed ±0.5%, ±0.25 pp for margins) |
| Sequential guide direction | Next-quarter revenue guide midpoint vs. the revenue just reported: **up** (> +1%), **flat** (±1%), **down** (< −1%) |

Why "sequential guide direction" in addition to the extracted raised/lowered label: most chip
companies give a fresh one-quarter guide every quarter, so "raised vs. the old guide" often
doesn't apply. Comparing the new guide to the quarter just reported is objective and available
for nearly every release. *(The +/−1% flat band was approved 2026-11-30.)*

## 3. Primary questions (locked 2026-11-30)

**P1. Said vs. delivered → reaction.** Do releases where the company **beat** its own prior
next-quarter revenue guidance have a different **tradeable day-20 excess return vs. SMH** than
releases where it only **met or missed**? Does the day-1 direction persist to day 20?
- Primary comparison: beat vs. met-or-missed (misses are likely rare because companies tend to
  guide conservatively; they are reported on their own only if n ≥ 10, and the rate of misses
  is itself reported).

**P2. Forward guide and tone.** Does the **sequential guide direction** (up vs. flat/down)
predict tradeable day-1 and day-20 excess returns vs. SMH, and within "guide up" releases, is
the reaction weaker when the tone is **cautious**?

**P3. Already priced in.** On average, what share of the day-1 total reaction has already
happened by the first tradeable open, and from that open, does the move **continue or reverse**
by day 20?
- This uses every release, so it has the largest sample and the tightest intervals.

**Moved to exploratory:** "Do high-credibility companies react less to any single quarter?"
The unit there is the *company* (only ~25), and each credibility score rests on ~8 quarters,
so the test would be badly underpowered. It is still computed and shown, but labeled exploratory.

## 4. How the primary questions are analyzed

- **Measure:** tradeable excess return vs. SMH is primary; total reaction is always shown next to
  it; SPY-excess is a robustness check.
- **One-offs:** releases with a major one-off (acquisition, impairment, CEO change,
  merger, etc.) are excluded from the default view. Every result is also run with them included.
  - *Written rule (added 2026-11-30, Chris's choice):* Claude's `major_one_off` flag is only a
    candidate. A flag counts when it is one of: an acquisition, merger or divestiture announced
    or closed that is large for the company; an impairment, restructuring, inventory or other
    charge of **at least 5% of the quarter's revenue**; a CEO change; a stock split; a
    government stake or large equity deal; a legal settlement of at least 5% of revenue. Tax
    items, buybacks, dividends, accounting-definition changes and customer agreements do not
    count. Each decision and its reason is in `data/review/one_off_review.csv`.
  - *Details made explicit in Phase 5 (2026-11-30), matching the pilot decisions:* "large"
    deal = at least 25% of the quarter's revenue, or a merger of the company itself; a deal
    counts in the release where it is announced and the release where it closes, not while
    pending; a stock split counts in the first release after it takes effect; a company that
    is the **target** of a pending takeover counts every release while the deal is pending,
    because its price then tracks the deal, not the results.
  - *Honest note:* this rule was written after the first pilot run had been seen (Claude had
    flagged 34 of 72 releases, many tiny). It follows the event list above rather than any
    result, and both views are always reported, but readers should know the order.
- **Timing:** BMO and AMC are pooled; during-market and "unclear" releases are excluded and counted.
- **Statistics:** for each group, n, mean, median, and a **95% bootstrap confidence interval**.
  For a difference between groups, the CI of the difference.
- **Company-clustered bootstrap:** releases from the same company aren't independent (NVDA's
  8 quarters resemble each other), so the bootstrap resamples *companies*, not single releases.
  This gives honest, wider intervals.
- **Minimum n:** no average shown for any group with n < 10 ("not enough data").
- **Multiple questions:** there are 3 primary questions; a result is only described as clear if
  its 95% CI excludes zero, and we say plainly that with 3 tests, one could look clear by chance.
- **Pilot results** (8 companies) are labeled "pilot" and are not used to change the questions.

## 5. Exploratory analyses (never presented as the main finding)

Reaction by extracted guidance label (raised/maintained/lowered…), by tone alone, by theme,
by segment (design / IDM / equipment), by company size, by credibility tier, SPY-excess results,
volume-ratio patterns, and the gross-margin and EPS versions of beat/met/missed.

## 5b. Leadership-change module (exploratory, added 2026-11-30 at Chris's request)

Every result here is labeled a **case study**: there are only a handful of changes per company,
and each has its own story, so no averages or tests are reported.

- **Source:** 8-K filings with Item 5.02, same window as the earnings releases. Item 5.02 also
  covers board seats and pay plans, which are excluded.
- **Scope (Chris):** top officers only. **Primary** = CEO or CFO (they set and present guidance).
  **Secondary** = COO or president only, kept in the data but shown separately. A CEO who is
  also president is one change, not two. A repeated filing (e.g. an 8-K/A) counts once.
- **Classification (Claude, `prompts/leadership_v1.md`):** role, interim/permanent,
  internal/external (appointments), sudden/planned, stated reason, with a supporting quote.
  Filings that never name a top-officer title are skipped by a keyword check and listed.
- **Announcement-day reaction:** total excess return vs SMH (last close before the filing to
  the close on day 0 and day 1). Total, not tradeable, because these filings often land during
  market hours. Filings on an earnings day are flagged as confounded.
- **Before vs. after:** up to 4 releases on each side, same company. Guides count on the side
  whose management published them; tone counts on the side of the release.

## 6. Known limitations (also in README and dashboard)

- **No consensus estimates:** "beat" means vs. the company's own guidance only.
- **SEC acceptance time may lag the press release** (wire release can go out minutes earlier).
- **Daily data hides intraday moves**; "tradeable" assumes you could trade at the official open.
- **Survivorship bias:** today's company list is applied to past years.
- **One sector, small sample** (~200 releases, ~25 companies).
- **Unusual period:** the 2024–26 AI boom makes chip results atypical.
- **Benchmark overlap:** NVDA, AVGO and other large names are a big share of SMH, so their
  excess return vs. SMH is partly measured against themselves. SPY-excess is shown as a check.
- **Some guidance can't be matched** (basis changes, metric redefinitions); counted, not forced.
- **Extraction errors:** values were read from each release by Claude Sonnet 5.5 and spot-checked by the owner.
