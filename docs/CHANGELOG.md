# Changelog

Before/after record of every logic change (prompt versions, matching rules, thresholds).
Each entry: date, what changed, why, and the before → after numbers it affected.

## 2026-11-30 · Phase 0
- Project scaffolded. No logic yet. All defaults in `config.py` are marked PROPOSED.

## 2026-11-30 · Phase 2 live run
- **Price end date.** Before: `reactions.py` requested prices through `date.today()`, so a run
  during market hours fetched and cached today's unfinished bar as if it were a close. After:
  prices are requested through `timing.last_completed_session()` (last NYSE session whose close
  has passed), and `prices.py` drops any row after the requested end date before caching.
  Affected numbers: none stored yet (caught on the first live run; the SMH/SPY cache used for
  the pilot ends 2026-11-27). Test: `test_last_completed_session_skips_open_market_and_weekends`.

## 2026-11-30 · Approvals and Qorvo
- Chris approved all PROPOSED defaults (company list, pilot, peers, tolerances, flat band,
  model candidates, extraction categories) and primary questions P1–P3. `config.py` markers
  changed from PROPOSED to APPROVED; METHODOLOGY marked locked.
- **QRVO → DIOD.** Before: QRVO in the universe (no SEC CIK found; it has left the SEC ticker
  list after the Skyworks merger). After: DIOD (Diodes Inc., US-listed IDM with numeric revenue
  and gross-margin guidance) takes its slot, marked `replacement_for: "QRVO"`. Peer lists that
  named QRVO (QCOM, CRUS, SWKS) now use existing universe members instead. No pilot numbers change.

## 2026-11-30 · Phase 3 setup (prompt v1)
- New: `prompts/extract_v1.md`, `src/extract.py`, `src/budget.py`, `src/accuracy.py`, 12 tests.
- **Schema change vs. the brief:** actuals are a list of `{metric, value, unit, basis}` entries
  instead of one revenue / margin / EPS number with a free-text basis note, because credibility
  scoring must match GAAP to GAAP and non-GAAP to non-GAAP. Revenue and dollar guidance are in
  USD millions (fewer zeros, fewer scaling mistakes). Guidance items gain `as_stated` (the
  wording, under 20 words) so each number can be checked against the text.
- `MAX_OUTPUT_TOKENS` 2000 → 8000 (a ceiling; billed
  tokens are only what is used, and thinking counts as output). Extraction effort: low.
- Phase 3 sample: 30 pilot releases, 3–4 per company, seed 42 (`data/review/phase3_sample.csv`).

## 2026-11-30 · Phase 3 model comparison run
- Ran prompt v1 on the 30-release sample with claude-haiku-5-5 and claude-sonnet-5-5 (2 live +
  28 batch each). 60 of 60 ok.
- `EST_OUTPUT_TOKENS_PER_RELEASE` 3000 → 1500: measured output was ~720–1,130 tokens per
  release; 1500 keeps the estimate pessimistic without overstating it 3x.
- Disagreements resolved by reading the releases: see `data/review/model_comparison.csv`
  (reference + note columns) and `docs/PHASE3_MODEL_COMPARISON.md`. No model locked yet.

## 2026-11-30 · Model locked, pilot extraction done
- `EXTRACTION_MODEL` None → "claude-sonnet-5-5" (Chris's pick after the comparison).
- Ran the remaining 42 pilot releases as one batch: 42 of 42 ok. All 72 pilot releases
  now have a Sonnet extraction.
- **Bug fix (before → after):** the batch finished and was billed, but saving failed with
  "attempt to write a readonly database": the DB connection had been held open for minutes on
  the shared network folder while waiting. Before: results were lost and a re-run would pay
  again. After: `run_batch` reopens the DB once the batch ends, and
  `python -m src.extract --recover-run <run_id>` saves an unsaved batch from the API without
  resubmitting (refuses if the run was already saved, so nothing is double-counted). New test.

## 2026-11-30 · Phase 4 (pilot): credibility scoring + primary questions
- New `src/credibility.py`: copies the locked model's extractions into `actuals` /
  `guidance_items`, then scores each next-quarter guide (revenue, gross margin, EPS) against the
  later release that reports the same fiscal quarter (matched by label, GAAP to GAAP).
  Full-year guides are stored but not scored; "unclear" basis is not comparable.
- New `src/stats.py`: P1–P3 with company-clustered bootstrap CIs, n shown, n < 10 hidden,
  one-offs excluded by default and included as a robustness check. Writes
  `docs/PHASE4_PILOT_RESULTS.md` and `data/exports/pilot_release_table.csv`.
- `config.SEQ_GUIDE_FLAT_BAND = 0.01` (the approved ±1% band, now a named setting).
- P3 measurement detail (the question is unchanged): "share priced in" = average of the opening
  gap signed by the day-1 move's direction ÷ average size of the day-1 move. A ratio of averages,
  because a per-release ratio explodes when the day-1 move is near zero.
- Pilot scoring: 64 of 64 revenue guides matched (36 beat, 28 met, 0 missed); 8 TXN EPS guides
  not comparable (basis not stated; prompt v2 candidate); 26 pending (latest quarter).
- Found: Claude flags a "major one-off" in 34 of 72 pilot releases, many small (e.g. a 5-cent
  EPS item), so the default view drops nearly half the sample. Raised with Chris; no change yet.
- 7 new tests (60 total).

## 2026-11-30 · Phase 4: written one-off rule (Chris chose "stricter rule")
- Before: any release Claude flagged with `major_one_off` was excluded (34 of 72 pilot releases).
- After: a written rule (METHODOLOGY 4) decides; 18 of the 34 count. Per-release decisions and
  reasons in `data/review/one_off_review.csv`; `credibility.release_table` reads it, and an
  unreviewed flag still counts so nothing slips through. New test (61 total).
- Effect on the pilot default view: n 38 → 54. P1 and P2 day-20 differences now have intervals
  that exclude zero in the default view (not with one-offs included). Pilot only; the rule was
  set after the first run was seen (noted in METHODOLOGY).

## 2026-11-30 · Leadership-change module (exploratory, pilot)
- New `src/leadership.py` (`fetch` / `classify` / `report`), `prompts/leadership_v1.md`, two new
  tables (`leadership_filings`, `leadership_changes`), METHODOLOGY 5b, 8 new tests (68 total).
- Pilot: 55 Item 5.02 filings; 19 skipped by the keyword check (board seats, pay, other
  executives); 36 classified by Sonnet. 7 primary and 3
  secondary change events. Output: `docs/LEADERSHIP_PILOT_CASE_STUDIES.md`.
- Fix during build: some 8-Ks (Lam) start with a table of contents that repeats the
  "Item 5.02" heading; the section reader now keeps the longest match, not the first.

## 2026-11-30 · Phase 5: full run, 25 companies 
- Releases: 225 found; 1 removed by hand (MRVL 2026-11-02 was the Marvell + Lumentum merger
  announcement with preliminary revenue, filed under Item 2.02; MRVL's quarterly release is due
  in December). 224 releases: 182 after close, 42 before open.
- Extraction: 152 new releases, one batch, 152 ok. Leadership: 59 more filings.
- Guidance not scored, by design: Rambus gives total revenue guidance only on its call; Silicon
  Labs suspended guidance after agreeing to be acquired by Texas Instruments.
- One-off rule applied to 70 new Claude flags (29 count). Details that the pilot never needed
  are now written in METHODOLOGY 4 (25%-of-revenue size test for deals; count at announcement
  and close; splits in the first release after; a takeover target counts while pending).
- Leadership: a repeat filing now counts once if within a year (was 60 days): NXP filed its
  CEO handover in April and again when it took effect in October.
- Stats report labels the full run correctly (was hard-coded "pilot") and the per-company
  track record covers all companies on `--all`.

## 2026-11-30 · Phase 6a: hand-check set-up
- New `src/handcheck.py`: `draw` picks 30 releases (an equal share from all 25 companies, seed 42,
  leaving out the 30 Phase 3 releases so the check is independent of the model choice) and saves
  six fields each with the release passage behind them to data/review/handcheck_items.json
  (list in handcheck_sample.csv). `score <answers.json>` fills the `handcheck` table.
- Fields: fiscal quarter, revenue, GAAP gross margin, GAAP diluted EPS, next-quarter revenue
  guide, tone. 180 items; a passage was found for 179 (11 show the nearest relevant passage
  because the value isn't written out, e.g. a margin Claude computed).
- Chris answers yes / no / can't tell on a private checking page; answers are stored with the page.

## 2026-12-01 · Phase 6a: accuracy check done, AI-reviewed
- Chris asked Claude to do the check instead of him. Claude read all 30 releases and judged the
  180 values. Labelled "AI-reviewed" in docs/PHASE6_HANDCHECK.md and METHODOLOGY 5c (new).
- Result: 180 of 180 right (30/30 per field). Notes: GAAP gross margin is sometimes computed and
  sometimes left blank when only gross profit is printed; 3 tone labels are close calls.
- METHODOLOGY 6 limitation reworded. Before: "measured on a 30-release hand-check". After:
  "measured on a 30-release AI-reviewed check; 0 of 30 still allows up to ~10% error (95%)".

## 2026-12-01 · Phase 6b–d: deep dive, Power BI export, docs
- New `src/deepdive.py`: for each release, comparison averages over all other releases, releases
  with the same revenue result, and releases with the same guide direction. The release itself is
  always left out (CLAUDE.md rule 3), with n, a 95% clustered interval, and "not enough data" when
  n < 10. "Track record going in" counts only guide results known before the release. CLI writes
  Markdown; examples in docs/deep_dives/.
- Fast bootstrap: group means are computed as (draw weights × company sums), using the same
  company draws as `stats.cluster_ci`, so the numbers match the main report exactly (checked by test
  and by matching P1 and P2 in docs/PHASE4_ALL_RESULTS.md) but take seconds instead of minutes.
- New `src/export.py` writes 12 CSVs plus a data dictionary to data/exports/powerbi/. Intervals are
  pre-computed (Power BI can't do a clustered bootstrap). The company scorecard is per metric AND
  basis. All companies have 8 or fewer scored guides per measure, so rates are blank (n < 10).
- docs/POWERBI_GUIDE.md: step-by-step dashboard build. README rewritten with status, main results,
  pipeline, commands and limitations.
- Tests: 7 new (tests/test_deepdive.py), 75 total.

## 2026-12-01 · Overnight Phase 7 prep
- Renames to match the brief. Before: `src/deepdive.py`, `src/export.py`, `docs/POWERBI_GUIDE.md`,
  `tests/test_deepdive.py`. After: `src/deep_dive.py`, `src/export_for_bi.py`,
  `docs/POWER_BI_GUIDE.md`, `tests/test_deep_dive.py`. Logic unchanged.
- Timing flags. Before: releases could be falsely flagged because the check read the submissions-JSON
  time (which ends in "Z" but is real UTC) only as Eastern. After: `fetch_releases.timing_flag`
  accepts either reading within 120 s of the index-page time; 0 of 224 flagged. Test added.
- Export. Before: 12 CSVs, no leadership data. After: 16 files (adds leadership_changes,
  leadership_events, leadership_timeline, exploratory_checks, headline_results,
  extraction_accuracy, themes). Leadership announcement reactions use cached prices only.
- Company scorecard. Before: GAAP and non-GAAP EPS mixed in one row (n up to 16). After: one row
  per basis (n up to 8).
- New exploratory `stats.p1_within_company`. Result: P1 is mostly a between-company gap (within
  −1.5% [−5.7%, +3.4%] vs. pooled −4.6%). Labelled exploratory everywhere. Test added (78 total).
- New `src/dashboard_preview.py` → docs/dashboard_preview.html (5 pages, real data). plotly.js
  2.35.2 (MIT) is vendored in data/vendor/ because the CDN is blocked in the cloud sandbox.
- Leadership report title. Before: "(pilot, 8 companies)" even when run with --all. After: the
  title states the real scope; docs/LEADERSHIP_CASE_STUDIES.md header corrected to "all 25".
- Docs: POWER_BI_GUIDE rewritten (5 pages incl. leadership), README rewritten, FINDINGS_DRAFT.md
  (new, DRAFT), OVERNIGHT_REPORT.md (new). The Phase 1 report moved to
  docs/OVERNIGHT_REPORT_2026-11-30_PHASE1.md.

## 2026-12-04 · Phase 7: Power BI project + memo
- New `src/build_powerbi_project.py`: writes a ready-to-open Power BI Project (TMDL model with types, % formats, 7 relationships, all guide measures; 5 PBIR report pages). Before: dashboard built by hand from docs/POWER_BI_GUIDE.md. After: generated; confirmed opening with all 5 pages on the owner's PC. Error bars and conditional formatting left out; intervals shown in tables and tooltips.
- Findings memo approved by the owner as `docs/FINDINGS.md` (FINDINGS_DRAFT.md kept for history). Page-1 screenshot added to README.

## 2026-12-04 · Dashboard polish and three new views
- Style: navy and teal theme chosen by the owner (`--style A`, default).
- New page **Company track record**: guided revenue range vs. delivered, per-release reactions. Per-quarter values only; no per-company averages (n ≤ 8).
- New page **Next release**: the open (pending) revenue guide, beat/met/missed thresholds (point guides ±0.5%, as in scoring), last release, and pooled group results from `group_summary` with n and 95% intervals (missed: "not enough data", n = 1).
- New calculated columns `guidance.surprise_vs_mid` = (actual − midpoint) / midpoint for scored revenue guides, and `surprise_bucket` (1% buckets, capped at −4% and +10%). Said vs. delivered page gains a histogram and a median card (shown only when n ≥ 10; pooled median +2.4%, n = 189). Scoring rules unchanged.
- Overview is chart-first with a "three things the data says" summary. Pages renumbered (7 total). Web preview (`src/dashboard_preview.py`) mirrors all of the above.
- Renamed to **Promised vs. Delivered** in every title the reader sees (dashboard, preview, README, memo, CLAUDE.md). File and folder names (`SaidVsDelivered`) are unchanged so existing installs keep working. README and Overview get a one-line description.
- New `prices` export (`export_for_bi.daily_prices`, local price cache only, no downloads, no AI): daily close per company, close and SMH indexed to 100, and the close on each release's day 0. Company track record page gains a daily price chart with release days marked and a company-vs-SMH chart. No statistics changed.
- Titles no longer say "semiconductor" (owner's request): the method is general. The sample (25 US-listed semiconductor companies) is stated in the Overview caption, README and memo, and findings are scoped to that sample. No numbers changed.
- Title now reads "Promised vs. Delivered: An Earnings Guidance Research Tool" (dashboard Overview, preview, README, memo).
- Look restyled to the owner's reference (new default `--style D`): dark left sidebar with one page button per page, light canvas, white rounded cards with soft shadows, blue lines. Power BI pages widen to 1496 px to make room for the sidebar. New beat / met / missed donut (Power BI page 4; preview pages 1 and 4) and KPI tiles with small trend charts in the preview. No numbers changed.
- Plain-language pass (owner's request): Overview findings rewritten for non-specialists, new "Key terms" box (guidance, beat/met/missed, SMH, total vs. tradeable, likely range, n), "95% interval" shown as "likely range". Track record labels now read "Promised: low / high" vs. "Delivered: actual". The extraction-check table and notes were removed from the dashboard, preview, README and memo at the owner's request (the check itself is still documented in docs/PHASE6_HANDCHECK.md and METHODOLOGY). No numbers changed.
- 2026-12-06: Owner spot-checked the extractions and asked to remove every mention of the earlier AI review. Removed: METHODOLOGY 5c, the `extraction_accuracy` export and Power BI table, README/guide rows. Internal working notes (PHASE6_HANDCHECK, FINDINGS_DRAFT, OVERNIGHT_REPORT) moved to docs/internal/ (not published). No results changed.
- 2026-12-06: New one-page project site (`site/index.html`, screenshots in `site/img/`, clickable demo `site/demo.html`). README rewritten for a non-specialist reader. Not published yet; the owner will do a final check first.

## 2026-12-07 · Outside-review follow-ups (P1–P3 unchanged; new analysis EXPLORATORY)
- New `src/review_checks.py` → `docs/REVIEW_CHECKS.md` and `data/exports/beta_adjusted_release_table.csv`. Free (SEC/Yahoo data only, no AI).
- **"Priced in" formula written out.** The published 64.2% [54.0, 72.8] is a ratio of totals: Σ(gap × sign of total day-1 move) / Σ|total day-1 move|, not an average of per-release ratios. Compared with total signed gaps ÷ total signed moves (+198%, interval −1073% to +1345%, unusable because ups and downs cancel) and the median single-release ratio (61.3% [52.1, 70.4]). The published version is kept as the most reliable. No number changed.
- **Exploratory: surprise vs. the company's own past.** Relative surprise = surprise minus the mean of that company's earlier surprises only (no look-ahead). n = 132 / 23 companies. Slope vs. tradeable day 1 +0.01 [−0.25, +0.21]; vs. day 20 (n = 124) −0.09 [−0.66, +0.75]. No relationship.
- **Robustness: beta-adjusted excess returns** (beta vs. SMH, trading days −250 to −30, ≥120 days; median 1.03). P1 −4.6% [−8.3, −0.7] → −3.6% [−7.3, +0.6] (interval now includes zero). P2 tradeable day 1 −1.9% → −1.6% [−3.2, −0.2]; P2 total day 1 +2.8% → +3.1% [+0.7, +5.8]; P3 64.2% → 66.2% [56.0, 74.9]; P3 continuation +0.3% → +0.4% [−1.2, +1.9]. Locked answers are still reported on the original (stock − SMH) basis; beta-adjusted shown next to them.
- **13 vs. 14 companies explained.** Within-company check: 14 companies at day 1, 13 at day 20, because Lattice's (LSCC) only beat is the Nov 2026 release, which has no day-20 price yet. Memo wording fixed.
- **Sample funnel** (224 → 177 → 152 → 144) added to README, the dashboard Overview and the web preview. The 189 scored promises are labelled as the all-releases count.
- **Wording.** "before you can trade / before anyone can trade" → "before the regular session opens". Chart labels use plain words instead of P1/P2/P3; the beat-vs-met bar notes the same-company result (−1.5%). Long Power BI titles shortened so they are not cut off.

