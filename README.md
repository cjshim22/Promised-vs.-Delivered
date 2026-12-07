# Promised vs. Delivered: An Earnings Guidance Research Tool

Every quarter, companies promise investors a revenue range for the next quarter. This tool checks
every one of those promises against what the company actually delivered, then measures how the
stock reacted.

> **Research tool, not investment advice.** "Beat / met / missed" always means versus the company's
> **own** promise (its guidance). No Wall Street consensus estimates are used. Results describe what
> happened in this sample, always with sample sizes.

![Power BI dashboard, overview page](docs/img/dashboard_overview.png)

**Sample used for this study:** 25 US-listed semiconductor companies, Sept 2024 to Nov 2026, taken
straight from SEC filings. The method works for any company that gives guidance; the findings
describe this sample only.

## In 30 seconds
| | |
|---|---|
| **Question** | When a company beats or misses its own forecast, what does the stock do, and can an ordinary investor act on it in time? |
| **Data** | 224 earnings reports from SEC EDGAR, 189 revenue promises checked, daily prices |
| **Method** | Claude reads each report into structured data; Python scores every promise; a company-clustered bootstrap gives the likely ranges |
| **Output** | A 7-page Power BI dashboard generated from code, a clickable web version, and a findings memo |

## What we found (plain words)
1. **Companies usually promise less than they deliver.** Of 189 revenue promises, 80 came in above
   the range, 108 inside it and only 1 below. The typical result landed about 2.4% above the middle.
2. **Most of the move happens before the regular session opens.** About 64% of the first day's stock move is
   already in the opening price (likely range 54% to 73%). After the open there is no consistent drift.
3. **"Beat" mostly tells you which company it is.** Stocks that beat did 4.6% worse over 20 days than
   those that met, but some companies beat every time; within the same company the gap is not clear
   (exploratory check), and adjusting for how much each stock usually moves with the chip index
   shrinks it to −3.6%, within the range of no effect.

Full write-up: [`docs/FINDINGS.md`](docs/FINDINGS.md).

### From 224 reports to the main result
| Reports | Step |
|---|---|
| 224 | earnings reports found in SEC filings (Sept 2024 to Nov 2026) |
| 177 | after leaving out reports with a major one-off, like a merger or a big charge (written rule) |
| 152 | have a revenue promise from the quarter before to check (beat / met / missed) |
| 144 | also have 20 trading days of prices afterwards (used for the main beat-vs-met result) |

Across all 224 reports, 189 revenue promises could be checked (the 189 figure includes reports with one-offs).


**Built with:** Python (pandas, SQLite), SEC EDGAR, the Claude API (Batch, structured output),
a company-clustered bootstrap for the statistics, Power BI (TMDL + PBIR project generated from code)
and Plotly for the web version.

## Website and demo
A one-page project site is in [`site/`](site/) (`index.html`, ready for GitHub Pages) with a
clickable web version of the dashboard at `site/demo.html`. No Power BI needed.

## What it does (technical)
Companies tell investors what next quarter will look like ("revenue of $7.1 billion, plus or minus
$400 million"). This project reads two years of those earnings releases straight from the SEC,
uses Claude to pull out what management **promised** (guidance, tone) and what it later **delivered**
(actuals), scores every guide, and measures how the stock reacted. The reaction is measured twice:
from the last close (**total**) and from the first price anyone could actually trade at after
the release (**tradeable**).

It answers three questions, fixed in advance ([`docs/METHODOLOGY.md`](docs/METHODOLOGY.md)):
- **P1.** Do releases that **beat** their own revenue guide move differently over the next 20
  trading days than releases that only **met** it?
- **P2.** Does the **direction of next quarter's guide** (up vs. flat/down) matter, and does a
  **cautious tone** weaken a guide-up?
- **P3.** How much of the reaction is **already priced in** by the first open, and does the move
  continue or reverse?

## Main results (technical detail)
Default view: 177 releases (before-open or after-close, written-rule one-offs left out). Returns are
excess vs. the SMH chip ETF. Brackets are 95% intervals from a company-clustered bootstrap.
Full tables: [`docs/PHASE4_ALL_RESULTS.md`](docs/PHASE4_ALL_RESULTS.md). Findings memo:
[`docs/FINDINGS.md`](docs/FINDINGS.md).

| | Result | n |
|---|---|---|
| Guidance | Of 189 scored revenue guides, **80 beat, 108 met, 1 missed**. Chip companies guide conservatively | 189 |
| **P3** | **64%** [54%, 73%] of the day-1 move was already in the opening price. From the open to day 20: +0.3% [−1.1%, +1.6%], a coin flip | 177 / 169 |
| **P1** | Beat minus met-or-missed, tradeable day 20: **−4.6%** [−8.3%, −0.7%]. The result holds vs. SPY and with one-offs included. **But** an exploratory check finds it is mostly a difference *between companies* (some always beat, some always meet). Within companies that do both, the gap is −1.5% [−5.7%, +3.4%] | 63 vs 81 |
| **P2** | Mixed. Guide up vs. flat/down: total day 1 **+2.8%** [+0.2%, +5.5%], tradeable day 1 **−1.9%** [−3.6%, −0.4%], day 20 unclear. The cautious-tone part can't be tested (only 1 cautious guide-up release) | 105 vs 65 |

**Robustness (exploratory):** with beta-adjusted returns instead of plain stock − SMH, P1 is −3.6% [−7.3%, +0.6%] (no longer clearly different from zero); P2 and P3 hardly change. Details and the exact "priced in" formula: [`docs/REVIEW_CHECKS.md`](docs/REVIEW_CHECKS.md).

With three questions, one interval could exclude zero by chance. Exploratory extras: per-release
[deep dives](docs/deep_dives/) and [leadership-change case studies](docs/LEADERSHIP_CASE_STUDIES.md)
(27 CEO/CFO changes, too few to generalize).

## Dashboard
Seven pages: **Overview** (chart of the three answers with 95% intervals, plus three plain-English takeaways), **Company track record** (one company's guided range vs. what it delivered, and how the stock reacted to each release), **Next release** (the open guide, what would count as beat / met / missed, and how similar past releases played out, all companies pooled; fills in when new filings arrive), **Promised vs. delivered** (every guide, by company, and how far results landed from the guide midpoint), **Market reaction** (total vs. tradeable moves by group), **Release deep dive** (one release against similar ones, itself left out) and **Leadership changes** (case studies).

- **Power BI:** `python -m src.build_powerbi_project --data-folder "C:\path\to\SaidVsDelivered\data"`
  writes a ready-to-open Power BI Project to `powerbi/SaidVsDelivered/` (open `SaidVsDelivered.pbip`).
  The data model (types, formats, relationships, 50+ DAX measures), theme and all pages are generated
  from code, so the dashboard is rebuilt in seconds whenever the data changes.
- **No Power BI?** Open [`docs/dashboard_preview.html`](docs/dashboard_preview.html) in any browser.
  It is self-contained and uses the same data.
- **Build it by hand instead:** [`docs/POWER_BI_GUIDE.md`](docs/POWER_BI_GUIDE.md) has every step
  and measure.

## How it works
```
SEC EDGAR 8-K (Item 2.02) ─► press-release text ─► Claude (structured JSON) ─► guidance + actuals
        │                                                                          │
        └─► acceptance time ─► before open / after close ─► prices ─► reactions    ▼
                                                                    └──► beat / met / missed
                                                                               │
              stats (P1–P3, clustered bootstrap) ◄────────────────────────────┘
                        │
                        ├─► docs/*.md reports      ├─► deep dive per release
                        └─► data/exports/powerbi/*.csv ─► Power BI + HTML preview
```
| Step | Code | What it does |
|---|---|---|
| 1. Companies | `src/universe.py` | 25 US-listed chip companies, their SEC IDs, segments and peers (from `config.py`) |
| 2. Releases | `src/fetch_releases.py`, `src/sec_client.py` | Finds each 8-K with Item 2.02, picks the press-release exhibit, caches every download, rate-limited |
| 3. Timing | `src/timing.py` | SEC acceptance time (New York) → before open / after close, day 0, first tradeable open (NYSE calendar) |
| 4. Reactions | `src/prices.py`, `src/reactions.py` | Total and tradeable returns at days 0, 1, 5, 20, excess vs. SMH and SPY, volume ratio |
| 5. Extraction | `src/extract.py`, `prompts/extract_v1.md` | Claude Sonnet 5.5 (Batch API, structured output) returns actuals, guidance, tone, themes, one-offs |
| 6. Credibility | `src/credibility.py` | Matches each guide to the later release that reports the same quarter; beat / met / missed |
| 7. Statistics | `src/stats.py` | P1–P3 with company-clustered 95% intervals; "not enough data" below n = 10 |
| 8. Model choice | `src/accuracy.py` | Model comparison (Phase 3) |
| 9. Leadership | `src/leadership.py`, `prompts/leadership_v1.md` | 8-K Item 5.02 officer changes, classified by Claude; case studies |
| 10. Deep dive | `src/deep_dive.py` | One release in context; every comparison leaves that release out |
| 11. Export | `src/export_for_bi.py`, `src/dashboard_preview.py` | Tidy CSVs for Power BI and the HTML preview |
| 12. Dashboard | `src/build_powerbi_project.py` | Generates the Power BI Project (model, measures, theme, 7 pages) |

### Design choices (one line each)
- **Two reaction clocks.** Total vs. tradeable separates "the news moved the stock" from "a reader
  could have acted on it". Their gap is P3.
- **Own-guidance only.** No consensus data is used, so "beat" means beating the company's own range. That is a
  narrower but fully checkable claim.
- **Pre-registered questions.** P1–P3 were locked before the full results were seen. Everything
  else is labeled exploratory.
- **Company-clustered bootstrap.** Releases from the same company are not independent, so the
  intervals resample whole companies.
- **No look-ahead.** A guide is only judged by a *later* release that reports the same fiscal quarter,
  and deep-dive comparisons always leave the release itself out.
- **Written one-off rule.** Claude flags candidates. A written rule (METHODOLOGY 4) decides which
  count, and every decision is in `data/review/one_off_review.csv`.
- **Reproducible.** Cached SEC and price data, a pinned model and prompt version, and seed 42.

## Model choice
- Sonnet 5.5 was chosen over Haiku 5.5 on 30 pilot releases
  ([`docs/PHASE3_MODEL_COMPARISON.md`](docs/PHASE3_MODEL_COMPARISON.md)).

## Setup (once)
```bash
# Python 3.11+
python -m venv .venv
# macOS/Linux:  source .venv/bin/activate      Windows:  .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
# then edit .env:  SEC_USER_AGENT="Your Name your@email.com"   (the SEC requires it)
#                  ANTHROPIC_API_KEY=...  (only for the Claude steps)
```

## Run
```bash
python -m pytest                                   # all tests, no network, ~5 s
# --- data (free; SEC + Yahoo, cached) ---
python -m src.universe                             # look up SEC IDs, save companies
python -m src.fetch_releases                       # Phase 1: earnings releases (add --pilot for 8)
python -m src.reactions                            # Phase 2: timing + reactions
# --- Claude (needs ANTHROPIC_API_KEY) ---
python -m src.extract --model claude-sonnet-5-5 --sample all --batch   # Phase 3/5 extraction
python -m src.leadership fetch                     # leadership filings (free)
python -m src.leadership classify                  # classify leadership filings
# --- analysis (free) ---
python -m src.credibility                          # score guides vs. delivered
python -m src.stats --all                          # P1–P3 report, ~8 min
python -m src.leadership report --all              # leadership case studies
python -m src.deep_dive NVDA 2025-11-19 --save     # one release in context
python -m src.export_for_bi                        # Power BI CSVs, ~35 s
python -m src.dashboard_preview                    # docs/dashboard_preview.html
python -m src.build_powerbi_project                # powerbi/SaidVsDelivered/ (Power BI Project)
```
Everything is stored in `data/svd.db` (SQLite). SEC downloads are cached in `data/cache/sec/`
and prices in `data/cache/prices/`, so re-runs download nothing twice.

## Repository layout
```
config.py            all tunable values (companies, tolerances, model, seeds)
src/                 pipeline steps (table above)
prompts/             versioned Claude prompts
tests/               mocked tests (no network, no API calls)
data/svd.db          the database
data/review/         review files (one-off rule decisions)
data/exports/        flat release tables; powerbi/ holds the dashboard tables + data dictionary
data/vendor/         plotly.js (MIT) for the offline HTML preview
docs/                methodology, results, findings memo, case studies, guides, changelog
site/                one-page project website + clickable dashboard demo
powerbi/             generated Power BI Project (open SaidVsDelivered.pbip)
```

## Known limitations (full list: METHODOLOGY section 6)
- **No consensus estimates:** "beat" means vs. the company's own guidance, which is conservative, so
  "met" is the norm, not a disappointment.
- **P1 is mostly a between-company effect** (exploratory check). Don't read it as "beating
  is followed by a drop" within a company.
- **Small, unusual sample:** one sector, 25 companies, about 2 years, during the 2024–26 AI boom.
  Each company has at most 8 scored guides, so no per-company rates are shown (n < 10).
- **Survivorship bias:** today's company list is applied to past years.
- **Timing:** the SEC acceptance time can lag the press release. Daily prices hide intraday moves.
- **Tone** is Claude's reading of one quote.
- **Benchmark overlap:** NVDA, AVGO and other large names are part of SMH. SPY is shown as a check.

## Adding a sector
Add an entry to `SECTORS` in `config.py` (companies, segments, peers, benchmark ETF), set
`ACTIVE_SECTOR`, and re-run. No code changes are needed.
