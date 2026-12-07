# Power BI guide: building the Said vs. Delivered dashboard, click by click

This guide is written for a first-time Power BI user. You don't write any code. Every DAX formula
below can be copied and pasted as-is. Every number that needs statistics (n, 95% intervals, "not enough
data") is already worked out in the CSV files, because Power BI can't do the company-clustered
bootstrap the study uses.

**See the target first:** open [`docs/dashboard_preview.html`](dashboard_preview.html) in a browser.
It shows roughly what each page should look like, using the real data.

The dashboard has 5 pages:
1. **Overview**: the honest answers to the 3 pre-registered questions
2. **Said vs. delivered**: guidance credibility by company
3. **Market reaction**: total vs. tradeable moves by group
4. **Release deep dive**: one release in context
5. **Leadership changes**: case studies (exploratory)

Budget about 2–3 hours the first time.

---

## Part A. Setup

### A1. Install
1. Install **Power BI Desktop** (free) from the Microsoft Store. It runs on Windows only. On a Mac, use a
   Windows virtual machine, or build in the Power BI web service, where the menus differ slightly.
2. Open it and close the start screen. You'll see a blank report.

### A2. Refresh the data files (optional)
The files are already in `data/exports/powerbi/`. If anything in the project changes, run
`python -m src.export_for_bi` in the project folder. It takes about 35 seconds. Then click
**Home > Refresh** in Power BI.

### A3. Load the CSVs
Load these 14 files. For each one:
1. Click **Home > Get data > Text/CSV**.
2. Go to `data/exports/powerbi/`, select the file, and click **Open**.
3. A preview window opens. Check that **File origin** says "65001: Unicode (UTF-8)" and **Delimiter** says
   "Comma". Click **Load** (not Transform).

| # | File | What it is | Used on page |
|---|---|---|---|
| 1 | `companies.csv` | 25 companies | all (slicer) |
| 2 | `releases.csv` | 224 earnings releases, one row each | 2, 3, 4 |
| 3 | `headline_results.csv` | the answer to each question, with n and interval | 1 |
| 4 | `primary_differences.csv` | P1/P2 comparisons for every measure | 1 |
| 5 | `group_summary.csv` | group averages with n and interval | 3 |
| 6 | `company_scorecard.csv` | beat/met/missed counts per company | 2 |
| 7 | `guidance.csv` | every guidance number and how it turned out | 2, 4 |
| 8 | `deepdive_context.csv` | per release: comparisons that leave it out | 4 |
| 9 | `leadership_events.csv` | 34 leadership events (27 CEO/CFO) | 5 |
| 10 | `leadership_timeline.csv` | releases + leadership events in date order | 5 |
| 11 | `leadership_changes.csv` | one row per person changed | 5 |
| 13 | `data_dictionary.csv` | what each column means | 1 (optional) |
| 14 | `exploratory_checks.csv` | is P1 a company split? (exploratory) | 1 |

`reactions_long.csv` and `themes.csv` are optional extras. You can skip them.

### A4. Check the column types (5 minutes)
1. Click the **Table view** icon on the left (it looks like a grid).
2. In the **Data** pane on the right, click `releases`.
3. Click on each column header in this list and check **Column tools > Data type**:
   - `filing_date`: **Date**
   - `revenue_musd`, `next_q_rev_guide_*`, `gross_margin_gaap_pct`, `eps_*`, `volume_ratio`:
     **Decimal number**
   - every column ending in `_SMH` or `_SPY`: **Decimal number**, then
     **Column tools > Format > Percentage**, 1 decimal place
   - `one_off`, `in_default_sample`: **True/False**
4. Format these as **Percentage** with 1 decimal place too:
   - `group_summary`: `mean`, `ci95_lo`, `ci95_hi`
   - `primary_differences` and `headline_results`: `estimate`/`difference`, `ci95_lo`, `ci95_hi`
   - `deepdive_context`: every column ending in `__mean`, `__ci_lo` or `__ci_hi`
   - `leadership_events`: `announce_total_d0_SMH`, `announce_total_d1_SMH`
5. Set `releases[exhibit_url]` to **Column tools > Data category > Web URL**. This makes it
   clickable.

### A5. Relationships (5 minutes)
1. Click the **Model view** icon on the left (three linked boxes).
2. Power BI will have guessed some lines between tables. Click each line, look at which columns it
   joins, and press **Delete** if it isn't in the table below.
3. To create a missing link, drag the column from the first table onto the same column in the second
   table. In the dialog, check the **Cardinality** and set **Cross filter direction** to **Single**.
   Click **OK**.

| From (one side) | To (many side) | Column | Cardinality |
|---|---|---|---|
| companies | releases | ticker | One to many |
| companies | company_scorecard | ticker | One to many |
| companies | leadership_events | ticker | One to many |
| companies | leadership_timeline | ticker | One to many |
| companies | leadership_changes | ticker | One to many |
| releases | deepdive_context | release_id | **One to one** |
| releases | guidance | release_id | One to many |

`headline_results`, `primary_differences`, `group_summary`, `exploratory_checks`,
`extraction_accuracy` and `data_dictionary` stay **unlinked**. They're summary tables. Also delete any line Power BI drew
between `deepdive_context[ticker]` and `companies`; the link through `releases` is enough.

### A6. A home for the measures
1. Click **Home > Enter data**.
2. Name the table `_Measures`. Leave the single empty column as it is and click **Load**.
3. Each measure below goes in this table. Select `_Measures` in the Data pane, click **Home > New
   measure**, delete the text in the formula bar, paste the measure, and press **Enter**.
4. Once the first measure exists, right-click `Column1` in `_Measures` and choose **Delete from
   model**. The table then moves to the top of the list with a calculator icon.

---

## Part B. DAX measures (copy and paste)

**Golden rule:** a value that is already an average or a difference (`mean`, `difference`,
`estimate`, `ci95_*`, the `__mean` columns) must never be summed or averaged again. In every
visual, click the small arrow next to such a field and choose **Don't summarize**. The measures
below are for counts and for live averages over the `releases` table.

**About live averages:** Power BI can't compute the study's 95% intervals. Every live average below
therefore returns "not enough data" when n < 10 and always shows n. Titles of visuals that use them
must say *"exploratory, no interval"*. The headline numbers always come from the pre-computed tables.

### B1. Counts
```DAX
Releases = COUNTROWS ( releases )
```
```DAX
Releases (default view) =
CALCULATE ( [Releases], releases[in_default_sample] = TRUE () )
```
```DAX
Companies = DISTINCTCOUNT ( releases[ticker] )
```
```DAX
Guides scored =
CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] IN { "beat", "met", "missed" } )
```
```DAX
Guides beat = CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "beat" )
```
```DAX
Guides met = CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "met" )
```
```DAX
Guides missed = CALCULATE ( COUNTROWS ( guidance ), guidance[outcome] = "missed" )
```
```DAX
Beat rate (n>=10) =
VAR n = [Guides scored]
RETURN IF ( n >= 10, DIVIDE ( [Guides beat], n ), BLANK () )
```
```DAX
Beat rate label =
VAR n = [Guides scored]
RETURN
    IF (
        n < 10,
        "not enough data (n=" & n & ")",
        FORMAT ( [Beat rate (n>=10)], "0%" ) & " beat (n=" & n & ")"
    )
```

### B2. Live averages (exploratory, n shown, blank below 10)
```DAX
n Tradeable d20 = COUNT ( releases[tradeable_d20_SMH] )
```
```DAX
Avg Tradeable d20 =
VAR n = [n Tradeable d20]
RETURN IF ( n >= 10, AVERAGE ( releases[tradeable_d20_SMH] ), BLANK () )
```
```DAX
n Tradeable d1 = COUNT ( releases[tradeable_d1_SMH] )
```
```DAX
Avg Tradeable d1 =
VAR n = [n Tradeable d1]
RETURN IF ( n >= 10, AVERAGE ( releases[tradeable_d1_SMH] ), BLANK () )
```
```DAX
n Total d1 = COUNT ( releases[total_d1_SMH] )
```
```DAX
Avg Total d1 =
VAR n = [n Total d1]
RETURN IF ( n >= 10, AVERAGE ( releases[total_d1_SMH] ), BLANK () )
```
```DAX
Avg Tradeable d20 label =
VAR n = [n Tradeable d20]
RETURN
    IF (
        n < 10,
        "not enough data (n=" & n & ")",
        FORMAT ( [Avg Tradeable d20], "+0.0%;-0.0%" ) & " (n=" & n & ")"
    )
```
```DAX
Share priced in (live) =
VAR t =
    FILTER (
        releases,
        NOT ISBLANK ( releases[total_d1_SMH] ) && NOT ISBLANK ( releases[tradeable_d1_SMH] )
    )
VAR n = COUNTROWS ( t )
VAR num = SUMX ( t, ( releases[total_d1_SMH] - releases[tradeable_d1_SMH] ) * SIGN ( releases[total_d1_SMH] ) )
VAR den = SUMX ( t, ABS ( releases[total_d1_SMH] ) )
RETURN IF ( n >= 10, DIVIDE ( num, den ), BLANK () )
```
(This is the same "ratio of averages" formula as P3 in the study.)

### B3. Selected-release measures (page 4)
```DAX
Selected release = SELECTEDVALUE ( releases[release_label], "Pick one release in the slicer" )
```
```DAX
Said (guide given last quarter) =
VAR rid = SELECTEDVALUE ( releases[release_id] )
VAR g =
    CALCULATETABLE (
        guidance,
        REMOVEFILTERS ( releases ),
        guidance[actual_release_id] = rid,
        guidance[metric] = "revenue"
    )
VAR lo = MAXX ( g, guidance[low] )
VAR hi = MAXX ( g, guidance[high] )
RETURN IF ( ISBLANK ( lo ), "no earlier revenue guide", FORMAT ( lo, "$#,0" ) & "M – " & FORMAT ( hi, "$#,0" ) & "M" )
```
```DAX
Delivered (revenue) =
VAR v = SELECTEDVALUE ( releases[revenue_musd] )
RETURN IF ( ISBLANK ( v ), "n/a", FORMAT ( v, "$#,0" ) & "M" )
```
```DAX
Result vs guide = COALESCE ( SELECTEDVALUE ( releases[rev_outcome] ), "not scored" )
```
```DAX
Next-quarter guide =
VAR lo = SELECTEDVALUE ( releases[next_q_rev_guide_low_musd] )
VAR hi = SELECTEDVALUE ( releases[next_q_rev_guide_high_musd] )
RETURN
    IF (
        ISBLANK ( lo ),
        "none given",
        FORMAT ( lo, "$#,0" ) & "M – " & FORMAT ( hi, "$#,0" ) & "M (" & SELECTEDVALUE ( releases[seq_guide_dir] ) & ")"
    )
```
```DAX
Track record going in =
VAR n = SELECTEDVALUE ( deepdive_context[prior_guides_scored] )
RETURN
    n & " earlier guides: " & SELECTEDVALUE ( deepdive_context[prior_beat] ) & " beat, "
        & SELECTEDVALUE ( deepdive_context[prior_met] ) & " met, "
        & SELECTEDVALUE ( deepdive_context[prior_missed] ) & " missed"
```
```DAX
Similar releases d20 (left out) =
VAR n = SELECTEDVALUE ( deepdive_context[same_rev_outcome__tradeable_d20_SMH__n] )
VAR m = SELECTEDVALUE ( deepdive_context[same_rev_outcome__tradeable_d20_SMH__mean] )
VAR lo = SELECTEDVALUE ( deepdive_context[same_rev_outcome__tradeable_d20_SMH__ci_lo] )
VAR hi = SELECTEDVALUE ( deepdive_context[same_rev_outcome__tradeable_d20_SMH__ci_hi] )
RETURN
    IF (
        ISBLANK ( m ),
        "not enough data (n=" & n & ")",
        FORMAT ( m, "+0.0%;-0.0%" ) & " [" & FORMAT ( lo, "+0.0%;-0.0%" ) & ", "
            & FORMAT ( hi, "+0.0%;-0.0%" ) & "] (n=" & n & ")"
    )
```
```DAX
All releases d20 (left out) =
VAR n = SELECTEDVALUE ( deepdive_context[all__tradeable_d20_SMH__n] )
VAR m = SELECTEDVALUE ( deepdive_context[all__tradeable_d20_SMH__mean] )
VAR lo = SELECTEDVALUE ( deepdive_context[all__tradeable_d20_SMH__ci_lo] )
VAR hi = SELECTEDVALUE ( deepdive_context[all__tradeable_d20_SMH__ci_hi] )
RETURN
    IF (
        ISBLANK ( m ),
        "not enough data (n=" & n & ")",
        FORMAT ( m, "+0.0%;-0.0%" ) & " [" & FORMAT ( lo, "+0.0%;-0.0%" ) & ", "
            & FORMAT ( hi, "+0.0%;-0.0%" ) & "] (n=" & n & ")"
    )
```
```DAX
This release d20 =
VAR v = SELECTEDVALUE ( releases[tradeable_d20_SMH] )
RETURN IF ( ISBLANK ( v ), "not yet (under 20 trading days)", FORMAT ( v, "+0.0%;-0.0%" ) )
```

### B4. Leadership measures (page 5)
```DAX
Leadership events = COUNTROWS ( leadership_events )
```
```DAX
CEO/CFO events = CALCULATE ( [Leadership events], leadership_events[tier] = "primary" )
```
```DAX
Guides beat before = SUM ( leadership_events[before_beat] )
```
```DAX
Guides beat after = SUM ( leadership_events[after_beat] )
```
```DAX
Guides scored before = SUM ( leadership_events[before_guides_scored] )
```
```DAX
Guides scored after = SUM ( leadership_events[after_guides_scored] )
```
These are **counts for case studies**, not rates. Don't turn them into averages.

---

## Part C. The pages

To add a page, click **+** at the bottom. To rename one, double-click its tab. To add a visual,
click it in the **Visualizations** pane, then drag fields from the **Data** pane into its wells
(Axis, Values, and so on).

**Every page** gets this text box at the top (**Insert > Text box**). Copy it exactly:
> Research tool, not investment advice. "Beat / met / missed" is versus each company's own prior
> guidance. There are no Wall Street consensus estimates.

Theme: **View > Themes > Classic** keeps it plain. Colors used in the preview: beat = teal,
met = grey, missed = orange, CEO/CFO = dark blue.

### Page 1: Overview ("What we found")
| Visual | Fields | Settings |
|---|---|---|
| **Card** ×3 | `[Releases]`, `[Companies]`, `[Guides scored]` | Turn off "Category label", add titles "Releases", "Companies", "Revenue guides scored" (with `guidance[metric]` = revenue as a visual filter on the last card) |
| **Table** "The three questions" | `headline_results`: question, result, display, n, interval_excludes_zero | Don't summarize everything. Rename `display` to "Estimate [95% interval]". **Conditional formatting > Background color** on interval_excludes_zero: True = light teal |
| **Clustered bar chart** "Estimate with 95% interval" | Y-axis: `headline_results[result]`, X-axis: `headline_results[estimate]` (Don't summarize) | **Analytics pane (magnifier icon) > Error bars > Enable**, Upper bound = `ci95_hi`, Lower bound = `ci95_lo`. Add a constant X line at 0. Leave out the P3 share row (filter `question` is not P3, or use a separate card for it) because it is on a different scale |
| **Card** "Already priced in" | P3 share row's `display` | Visual filter: `headline_results[question]` = P3 and `result` contains "Share" |
| **Table** "Is P1 just a company split? (exploratory)" | `exploratory_checks`: metric, version, companies, n_beat, n_met_or_missed, display | Load `exploratory_checks.csv` too (unlinked). Title must say exploratory |
| **Text box** "How to read" | Paste the 5 bullets from `docs/FINDINGS_DRAFT.md` → Answers | |
| **Text box** "Limitations" | Paste the list from `docs/METHODOLOGY.md` section 6 | Small font, bottom of page |

### Page 2: Said vs. delivered
| Visual | Fields | Settings |
|---|---|---|
| **Slicer** | `company_scorecard[metric]` | Style: Tile (**Format > Slicer settings > Style**). Single select. Default: revenue |
| **Slicer** | `company_scorecard[basis]` | Tile. Revenue only has "gaap" |
| **Stacked bar chart** "Guides beat / met / missed, by company" | Y-axis: `company_scorecard[ticker]`, X-axis: `beat`, `met`, `missed` (Sum is fine because these are counts) | Colors: beat teal, met grey, missed orange. Sort by `beat` descending |
| **Text box** under it | "About 2 years of data gives each company at most 8 scored guides per measure, so no per-company rate is shown (n < 10). Counts only." | |
| **Card** | `[Beat rate label]` | Title "All companies, revenue": add visual filter `guidance[metric]` = revenue. Shows the pooled rate (n = 189) |
| **Slicer** | `companies[ticker]` | Dropdown, with search on |
| **Table** "Every guide and how it turned out" | `guidance`: ticker, published_in_quarter, metric, basis, low, high, actual_value, outcome, note | Filter `is_scored` = True for a cleaner view, or leave it unfiltered to show pending and not-comparable guides with their note |

### Page 3: Market reaction
| Visual | Fields | Settings |
|---|---|---|
| **Slicer** | `group_summary[view]` | Dropdown, single select, default "default (one-offs left out)" |
| **Slicer** | `group_summary[metric]` | Tile, single select, default "Tradeable day 20 vs SMH" |
| **Slicer** | `group_summary[dimension]` | Dropdown, single select, default "Revenue vs. prior guide (P1)" |
| **Clustered bar chart** "Average excess return with 95% interval" | Y-axis: `group`, X-axis: `mean` (Don't summarize) | Error bars as on page 1, with `ci95_hi`/`ci95_lo`. Visual filter: `display` is not "not enough data" |
| **Table** | `group_summary`: dimension, group, kind, n, n_companies, display | Conditional formatting: font grey where `kind` = exploratory. Title: "Groups (exploratory rows in grey)" |
| **Scatter chart** "Opening gap vs. move after the open" | X: `releases[gap_d1_SMH]`, Y: `releases[tradeable_d1_SMH]` (Don't summarize both), Details: `release_id`, Tooltips: `release_label` | Visual filter: `in_default_sample` = True. This is the picture behind P3 |
| **Card** | `[Share priced in (live)]` | Title "Share already in the open price (live, no interval)" |

### Page 4: Release deep dive
| Visual | Fields | Settings |
|---|---|---|
| **Slicer** | `releases[release_label]` | Dropdown, **single select on**, **search on** (Format > Slicer settings > Options) |
| **Card** (new card visual) | `[Selected release]` | Large title |
| **Multi-row card** "Said vs. delivered" | `[Said (guide given last quarter)]`, `[Delivered (revenue)]`, `[Result vs guide]`, `[Next-quarter guide]` | |
| **Multi-row card** "Tone and one-offs" | `releases[tone]`, `releases[tone_evidence]`, `releases[one_off_description]` | Word wrap on |
| **Card** | `[Track record going in]` | Title: "Known before this release" |
| **Table** "Stock reaction vs. similar releases (this release left out)" | `[This release d20]`, `[Similar releases d20 (left out)]`, `[All releases d20 (left out)]` | |
| **Table** "Day-1 detail" | `releases`: session, total_d1_SMH, tradeable_d1_SMH, gap_d1_SMH, volume_ratio | Don't summarize |
| **Table** "Guidance in this release" | `guidance`: metric, basis, period, low, high, outcome, note | Filtered automatically by the slicer through the relationship |
| **Table** "Source" | `releases[exhibit_url]` | Shows as a link |

The same view as a document, for any release: `python -m src.deep_dive NVDA 2025-11-19 --save`.

### Page 5: Leadership changes (case studies)
Title text box: **"Leadership changes: case studies (exploratory). 27 CEO/CFO events in 2 years.
Too few to generalize; each change has its own story."**

| Visual | Fields | Settings |
|---|---|---|
| **Slicer** | `leadership_events[tier]` | Tile: primary (CEO/CFO), secondary (COO/president) |
| **Slicer** | `companies[ticker]` | Dropdown |
| **Card** ×2 | `[CEO/CFO events]`, `[Leadership events]` | |
| **Table** "Events" | `leadership_events`: ticker, filing_date, summary, announce_total_d0_SMH, announce_total_d1_SMH, announce_confounded_by_earnings | Conditional formatting: grey font where confounded = True. Note under it: "Confounded = filed on an earnings day, so the move mixes both" |
| **Table** "Guides before vs. after (same company, up to 4 releases each side)" | `leadership_events`: ticker, filing_date, before_beat, before_met, before_missed, after_beat, after_met, after_missed, before_tone, after_tone | Don't summarize |
| **Table** "Timeline" | `leadership_timeline`: date, kind, detail | Slicer-driven by ticker. Sort by date. Conditional formatting: bold where `kind` starts with "leadership" |
| **Text box** | "Read with care: with at most 4 guides a side, one quarter changes the picture, and the industry cycle moves every company at once. Full write-up: docs/LEADERSHIP_CASE_STUDIES.md" | |

---

## Part D. Before you share it (checklist)
- [ ] Every average shows its n, and no average appears where n < 10.
- [ ] Headline numbers come from `headline_results`, `primary_differences` or `group_summary`
      (with intervals), not from the live measures.
- [ ] Visuals that use live averages say "exploratory, no interval" in the title.
- [ ] The disclaimer text box is on every page.
- [ ] Exploratory results and the leadership page are labeled as such.
- [ ] No investment-advice wording anywhere (CLAUDE.md rule 1).
- [ ] Save as `said_vs_delivered.pbix` in the project folder, and put a screenshot of page 1 in the
      README.

## If something goes wrong
- **A number looks far too big:** a field is being summed. Set it to **Don't summarize**.
- **"Can't determine relationships" or blank visuals:** go back to Model view and compare the links with
  the table in A5.
- **Percentages show as 0.05:** set the column's format to Percentage (A4).
- **A slicer shows "True/False" as text:** set the column's data type to True/False (A4).
- **The deep-dive cards show "Pick one release":** turn on **single select** in the slicer.
