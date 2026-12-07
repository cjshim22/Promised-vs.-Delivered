"""Static HTML preview of the Power BI dashboard (7 pages), built from the real export files.

Run:  python -m src.export_for_bi      (if the CSVs are not fresh)
      python -m src.dashboard_preview  -> docs/dashboard_preview.html (open in any browser)

Design choices (each one sentence, for interviews):
- It reads only the Power BI CSVs, so the preview shows exactly the numbers the dashboard will.
- Charts use plotly.js 2.35.2, inlined from data/vendor/ so the file works offline with no server
  and needs no Python packages beyond pandas (falls back to the pinned CDN copy if missing).
- Averages appear only with n and a 95% interval; groups below n = 10 say "not enough data".
"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd

import config

SRC = config.EXPORT_DIR / "powerbi"
OUT = config.ROOT / "docs" / "dashboard_preview.html"
PLOTLY_CDN = "https://cdnjs.cloudflare.com/ajax/libs/plotly.js/2.35.2/plotly.min.js"
PLOTLY_LOCAL = config.DATA_DIR / "vendor" / "plotly-2.35.2.min.js"   # MIT license, see plotly-LICENSE.txt


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.replace({np.nan: None})
    return json.loads(df.to_json(orient="records"))


def _prices() -> dict:
    """Per-company daily price arrays (compact): dates, close, both indexes, and release-day markers."""
    f = SRC / "prices.csv"
    if not f.exists():
        return {}
    px = pd.read_csv(f)
    out = {}
    for t, d in px.groupby("ticker"):
        r = d[d.release_label.notna()]
        out[t] = {"d": d.date.tolist(), "c": d.close.round(2).tolist(), "i": d.index_company.round(1).tolist(),
                  "b": d.index_bench.round(1).tolist(),
                  "rd": r.date.tolist(), "rc": r.release_close.tolist(), "rl": r.release_label.tolist()}
    return out


def load() -> dict:
    t = {n: pd.read_csv(SRC / f"{n}.csv") for n in (
        "releases", "headline_results", "primary_differences", "group_summary", "company_scorecard",
        "guidance", "deepdive_context", "leadership_events", "leadership_timeline",
        "exploratory_checks")}
    rel = t["releases"]
    g = t["guidance"]
    rev_g = g[(g.metric == "revenue") & g.outcome.isin(["beat", "met", "missed"])][
        ["actual_release_id", "low", "high"]].rename(columns={"actual_release_id": "release_id",
                                                              "low": "prior_low", "high": "prior_high"})
    dd = rel.merge(t["deepdive_context"].drop(columns=["ticker", "acceptance_et"]), on="release_id", how="left") \
            .merge(rev_g.drop_duplicates("release_id"), on="release_id", how="left")
    keep = ["release_id", "ticker", "release_label", "filing_date", "session", "fiscal_period", "revenue_musd",
            "rev_outcome", "prior_low", "prior_high", "next_q_rev_guide_low_musd", "next_q_rev_guide_high_musd",
            "seq_guide_dir", "tone", "tone_evidence", "one_off", "one_off_description", "total_d1_SMH",
            "tradeable_d1_SMH", "gap_d1_SMH", "tradeable_d20_SMH", "exhibit_url", "prior_guides_scored",
            "prior_beat", "prior_met", "prior_missed"] + \
           [c for c in dd.columns if c.startswith(("all__", "same_rev_outcome__", "same_guide_dir__"))]
    sc = t["company_scorecard"]
    rg = g[(g.metric == "revenue") & g.outcome.isin(["beat", "met", "missed", "pending"])].copy()
    rg["surprise"] = np.where(rg.outcome != "pending", (rg.actual_value - rg.mid) / rg.mid, np.nan)
    rg = rg.sort_values(["ticker", "target_quarter", "item_id"]).drop_duplicates(["ticker", "target_quarter"], keep="last")
    last = rel.sort_values("filing_date").groupby("ticker").tail(1)
    return {
        "kpi": {"releases": int(len(rel)), "companies": int(rel.ticker.nunique()),
                "default_n": int(rel.in_default_sample.sum()),
                "rev_scored": int(g[(g.metric == "revenue") & g.outcome.isin(["beat", "met", "missed"])].shape[0]),
                "rev_beat": int(((g.metric == "revenue") & (g.outcome == "beat")).sum()),
                "rev_met": int(((g.metric == "revenue") & (g.outcome == "met")).sum()),
                "rev_missed": int(((g.metric == "revenue") & (g.outcome == "missed")).sum())},
        "headline": _records(t["headline_results"]),
        "group": _records(t["group_summary"]),
        "scorecard": _records(sc[sc.metric == "revenue"].sort_values("beat")),
        "checks": _records(t["exploratory_checks"]),
        "scatter": _records(rel[rel.in_default_sample][["release_label", "gap_d1_SMH", "tradeable_d1_SMH"]]
                            .dropna()),
        "deep": _records(dd[keep].sort_values(["ticker", "filing_date"])),
        "lead": _records(t["leadership_events"]),
        "timeline": _records(t["leadership_timeline"]),
        "rguide": _records(rg[["ticker", "target_quarter", "published_in_quarter", "low", "high", "mid",
                               "actual_value", "outcome", "surprise"]]),
        "react": _records(rel.sort_values("filing_date")[["ticker", "fiscal_period", "filing_date", "rev_outcome",
                                                          "total_d1_SMH", "tradeable_d20_SMH", "segment"]]),
        "prices": _prices(),
        "last": _records(last[["ticker", "fiscal_period", "filing_date", "rev_outcome", "seq_guide_dir", "tone"]]),
    }


HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dashboard Preview</title>
__PLOTLY__
<style>
:root{--bg:#f6f6f4;--card:#fff;--ink:#1f2328;--muted:#656d76;--line:#e2e2de;--beat:#1f8a80;--met:#9aa0a6;--missed:#e07b39;--prim:#24476b;--accent:#24476b}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 "Segoe UI",system-ui,sans-serif}
header{background:var(--prim);color:#fff;padding:14px 20px}header h1{margin:0;font-size:19px}header p{margin:2px 0 0;opacity:.85;font-size:12.5px}
nav{display:flex;gap:4px;padding:0 16px;background:#fff;border-bottom:1px solid var(--line);flex-wrap:wrap}
nav button{border:0;background:none;padding:11px 14px;font:inherit;cursor:pointer;color:var(--muted);border-bottom:3px solid transparent}
nav button.on{color:var(--ink);border-color:var(--accent);font-weight:600}
main{max-width:1200px;margin:0 auto;padding:16px}
.page{display:none}.page.on{display:block}
.disc{background:#fff8e6;border:1px solid #f0dca0;border-radius:6px;padding:8px 12px;font-size:12.5px;margin-bottom:14px}
.grid{display:grid;gap:14px;grid-template-columns:repeat(12,1fr)}
.c{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 14px;min-width:0}
.c h3{margin:0 0 8px;font-size:13.5px}.c h3 small{font-weight:400;color:var(--muted)}
.s3{grid-column:span 3}.s4{grid-column:span 4}.s5{grid-column:span 5}.s6{grid-column:span 6}.s7{grid-column:span 7}.s8{grid-column:span 8}.s12{grid-column:span 12}
@media(max-width:800px){.s3,.s4,.s5,.s6,.s7,.s8{grid-column:span 12}}
.kpi{font-size:28px;font-weight:600}.kpi+div{color:var(--muted);font-size:12.5px}
table{border-collapse:collapse;width:100%;font-size:12.5px}th,td{text-align:left;padding:5px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600}tr.clear td{background:#e6f4f1}tr.expl td{color:var(--muted)}
.scroll{max-height:340px;overflow:auto}
select{font:inherit;padding:5px 8px;border:1px solid var(--line);border-radius:6px;background:#fff;max-width:100%}
.ctl{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:10px;align-items:center}.ctl label{font-size:12.5px;color:var(--muted)}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;color:#fff}
.beat{background:var(--beat)}.met{background:var(--met)}.missed{background:var(--missed)}
.note{color:var(--muted);font-size:12px;margin-top:6px}
dl{margin:0;display:grid;grid-template-columns:auto 1fr;gap:4px 12px}dt{color:var(--muted)}dd{margin:0}
.chart{width:100%;height:340px}
.funnel td{border:0;padding:4px 8px}.funnel td.fn{font-size:20px;font-weight:700;color:var(--prim);width:70px}
.gloss{grid-template-columns:1fr;gap:2px}.gloss dt{color:var(--ink);font-weight:600;margin-top:6px}.gloss dd{color:var(--muted);font-size:13px}
.donut{height:190px}.spark{height:42px;width:46%;flex:none}.krow{display:flex;justify-content:space-between;align-items:center;gap:8px}
.kh{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px;margin-bottom:6px}.ki{display:inline-grid;place-items:center;width:28px;height:28px;border-radius:8px;background:#EEF2FF;color:#2F5BEA}
.kf{display:flex;gap:8px;align-items:center;color:var(--muted);font-size:12px;margin-top:6px;flex-wrap:wrap}.badge{background:#E3F4F1;color:#127a6e;border-radius:6px;padding:1px 7px;font-weight:600}
.prog{height:8px;background:#E8ECF5;border-radius:6px;overflow:hidden;margin-top:16px}.prog i{display:block;height:100%;background:#2F5BEA;border-radius:6px}
.ptitle{margin:0 0 10px;font-size:22px}
.lede{font-size:15px;margin:0 0 14px}
.three{margin:0;padding-left:20px}.three li{margin-bottom:10px}
.big{font-size:18px;font-weight:600}.sc3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}@media(max-width:800px){.sc3{grid-template-columns:1fr}}
</style></head><body>
<header><h1>Promised vs. Delivered: An Earnings Guidance Research Tool</h1>
<p>Static preview of the Power BI target, built from the real export files (data/exports/powerbi). Not the dashboard itself.</p></header>
<nav id="nav"></nav>
<main>
<section class="page" data-title="1. Overview">
  <p class="lede">Checks every revenue promise management makes in its earnings releases against what the company later delivered, and measures how the stock reacted. Sample used for this study: 25 US-listed semiconductor companies, Sept 2024 to Nov 2026 (SEC filings).</p>
  <div class="grid">
    <div class="c s3 kt"><div class="kh"><span class="ki">▤</span>Earnings reports studied</div><div class="krow"><div class="kpi" id="k1"></div><div class="spark" id="k1s"></div></div><div class="kf"><span class="badge" id="k1b"></span><span id="k1t"></span></div></div>
    <div class="c s3 kt"><div class="kh"><span class="ki">▦</span>Companies studied</div><div class="krow"><div class="kpi" id="k2"></div><div class="spark" id="k2s"></div></div><div class="kf"><span class="badge" id="k2b"></span><span>US-listed semiconductor sample</span></div></div>
    <div class="c s3 kt"><div class="kh"><span class="ki">◎</span>Revenue promises checked</div><div class="krow"><div class="kpi" id="k3"></div><div class="spark" id="k3s"></div></div><div class="kf"><span class="badge" id="k3b"></span><span>beat their own guide</span></div></div>
    <div class="c s3 kt"><div class="kh"><span class="ki">◷</span>Move already in the opening price</div><div class="krow"><div class="kpi" id="k4"></div><div class="spark" id="k4s"></div></div><div class="kf" id="k4t"></div></div>
    <div class="c s7"><h3>Main results <small>(how much better (+) or worse (-) the stocks did than chip stocks overall; line = likely range; teal = clear result)</small></h3><div id="headChart" class="chart"></div></div>
    <div class="c s5"><h3>Revenue promises: beat / met / missed</h3><div id="donut1" class="donut"></div><h3 style="margin-top:6px">Three things the data says</h3><ol class="three"><li><b>Most of the move happens before the regular session opens.</b> About 64% of the first day's move is already in the opening price.</li><li><b>Companies usually promise less than they deliver.</b> Only 1 of 189 revenue promises was missed; the typical result lands about 2.4% above the middle of the promise.</li><li><b>"Beat" mostly tells you which company it is.</b> Stocks that beat did 4.6% worse over 20 days, but within the same company that gap is not clear (exploratory).</li></ol></div>
    <div class="c s12"><h3>The three questions in detail <small>(a result is clear when its likely range does not include 0%; highlighted = clear)</small></h3><div id="headTbl"></div></div>
    <div class="c s7"><h3>What the results mean, in plain words</h3><ol class="three"><li><b>Companies usually promise less than they deliver.</b> Of 189 revenue promises, 80 came in above the range, 108 inside it and only 1 below. So "met" is normal, not a letdown.</li><li><b>Beating the promise did not mean a better stock.</b> Over the next 20 trading days, stocks that beat did about 4.6% worse than chip stocks overall compared with those that met (likely range -8.3% to -0.7%). This is mostly because some companies beat every time; within the same company the gap disappears (exploratory check).</li><li><b>A raised forecast moves the stock before the regular session opens.</b> Counted from the previous close, stocks that raised next quarter's forecast did 2.8% better on day 1. Counted from the first price you could buy at, they did 1.9% worse: the jump happens overnight, then partly fades.</li><li><b>Most of the reaction is already in the opening price.</b> About 64% of the day-1 move (likely range 54% to 73%) is there at the open. After the open there is no consistent further drift (+0.3%, likely range -1.1% to +1.6%).</li></ol><p class="note">With three questions, one "clear" result could appear by chance, so treat any single result with care.</p></div>
    <div class="c s5"><h3>Key terms</h3><dl class="gloss"><dt>Guidance (the promise)</dt><dd>the revenue range a company says it expects for next quarter.</dd><dt>Delivered</dt><dd>the revenue the company actually reported for that quarter.</dd><dt>Beat / met / missed</dt><dd>delivered above / inside / below the promised range. Compared with the company's own promise, not Wall Street forecasts.</dd><dt>SMH</dt><dd>a fund that holds the biggest chip stocks. "vs SMH" = how much better or worse a stock did than chip stocks overall.</dd><dt>Total vs. tradeable</dt><dd>total starts at the last price before the news; tradeable starts at the first price an ordinary investor could actually buy at.</dd><dt>95% interval (likely range)</dt><dd>where the true answer most likely is. If it includes 0%, we can't rule out "no effect".</dd><dt>n</dt><dd>how many cases a number is based on. Averages need at least 10.</dd></dl></div>
    <div class="c s12"><h3>How we got from 224 reports to the main result</h3><table class="funnel"><tr><td class='fn'>224</td><td>earnings reports found in SEC filings (Sept 2024 to Nov 2026)</td></tr><tr><td class='fn'>177</td><td>after leaving out reports with a major one-off, like a merger or a big charge (written rule)</td></tr><tr><td class='fn'>152</td><td>have a revenue promise from the quarter before to check (beat / met / missed)</td></tr><tr><td class='fn'>144</td><td>also have 20 trading days of prices afterwards (used for the main beat-vs-met result)</td></tr></table><p class="note">Across all 224 reports, 189 revenue promises could be checked (the 189 figure includes reports with one-offs).</p></div>
    <div class="c s12"><h3>Extra check: is the "beat" result really about the company? <small>(exploratory: only companies that both beat and met)</small></h3><div id="chkTbl"></div>
      <p class="note">Once each company's usual result is taken out, the beat-vs-met gap shrinks and its likely range includes 0%: the difference is mostly between companies, not between quarters of the same company.</p></div>
  </div>
</section>
<section class="page" data-title="2. Company track record">
  <div class="ctl"><label>Company <select id="cSel"></select></label><span id="cRec" class="big"></span></div>
  <div class="grid">
    <div class="c s12"><h3>Daily closing price <small>($; orange dots = earnings release days, hover for the release)</small></h3><div id="cPx" class="chart" style="height:340px"></div></div>
    <div class="c s12"><h3>Company vs. the SMH chip ETF <small>(both set to 100 on the first day; above SMH = did better than chip stocks overall)</small></h3><div id="cIdx" class="chart" style="height:280px"></div></div>
    <div class="c s12"><h3>Promised vs. delivered revenue <small>($M; shaded band = the promised range, teal line = what was actually delivered; no company averages, n &lt; 10)</small></h3><div id="cBand" class="chart" style="height:380px"></div></div>
    <div class="c s12"><h3>How the stock moved after each report <small>(compared with chip stocks overall, SMH: first day, and the 20 trading days after the open)</small></h3><div id="cReact" class="chart" style="height:300px"></div></div>
    <div class="c s12"><h3>Promised vs. delivered, side by side, quarter by quarter</h3><div id="cTbl" class="scroll"></div></div>
  </div>
</section>
<section class="page" data-title="3. Next release">
  <div class="ctl"><label>Company <select id="nSel"></select></label></div>
  <div class="grid">
    <div class="c s6"><h3>Open revenue guide <small>(what management promised for the next report)</small></h3><div id="nOpen" class="big"></div><p id="nThr" class="note"></p></div>
    <div class="c s6"><h3>Track record so far</h3><div id="nRec" class="big"></div><p id="nLast" class="note"></p></div>
    <div class="c s12"><h3>This company's past results vs. the guide midpoint <small>(revenue, each quarter)</small></h3><div id="nSurp" class="chart" style="height:260px"></div></div>
    <div class="c s12"><h3>How similar past releases played out <small>(all companies pooled, default view; average excess vs SMH with 95% interval and n)</small></h3><div id="nScen"></div>
      <p class="note">Fills in on its own: when the company reports, rerun the pipeline and this guide moves into the track record and the next one appears. Pooled history, not a forecast for this company.</p></div>
  </div>
</section>
<section class="page" data-title="4. Promised vs. delivered">
  <div class="grid">
    <div class="c s8"><h3>Revenue guides: beat / met / missed, by company <small>(counts; at most 8 per company, so no per-company rate, n &lt; 10)</small></h3><div id="scChart" class="chart" style="height:560px"></div></div>
    <div class="c s4"><h3>All companies, revenue</h3><div id="donut2" class="donut"></div><div id="pooled"></div>
      <p class="note">Beat = actual above the top of the company's own range; met = inside it; missed = below. Point guides get ±0.5%.</p></div>
    <div class="c s8"><h3>How far above or below the guide midpoint revenue landed <small>(number of guides; 1% buckets, ends capped)</small></h3><div id="hist" class="chart"></div></div>
    <div class="c s4"><h3>Typical revenue result vs. guide midpoint</h3><div id="med" class="kpi"></div><div id="medN"></div></div>
  </div>
</section>
<section class="page" data-title="5. Market reaction">
  <div class="ctl"><label>View <select id="gView"></select></label><label>Measure <select id="gMetric"></select></label><label>Group by <select id="gDim"></select></label></div>
  <div class="grid">
    <div class="c s6"><h3>Average excess return with 95% interval</h3><div id="gChart" class="chart"></div></div>
    <div class="c s6"><h3>Groups <small>(exploratory rows in grey)</small></h3><div id="gTbl" class="scroll"></div></div>
    <div class="c s12"><h3>Opening gap vs. move after the open <small>(each dot a release, default view; the picture behind P3)</small></h3><div id="scatter" class="chart" style="height:420px"></div></div>
  </div>
</section>
<section class="page" data-title="6. Release deep dive">
  <div class="ctl"><label>Release <select id="dSel"></select></label></div>
  <div class="grid">
    <div class="c s6"><h3>Promised vs. delivered</h3><dl id="dSaid"></dl></div>
    <div class="c s6"><h3>Tone and one-offs</h3><dl id="dTone"></dl></div>
    <div class="c s12"><h3>Stock reaction vs. similar releases <small>(excess vs SMH; the release itself is left out of every group)</small></h3><div id="dTbl"></div></div>
  </div>
</section>
<section class="page" data-title="7. Leadership changes">
  <div class="disc" style="background:#eef3f8;border-color:#c9d8e8"><b>Case studies (exploratory).</b> Too few changes to generalize; each has its own story. Primary = CEO or CFO; secondary = COO or president.</div>
  <div class="ctl"><label>Tier <select id="lTier"><option value="primary">primary (CEO/CFO)</option><option value="secondary">secondary</option><option value="">all</option></select></label>
    <label>Company <select id="lCo"></select></label></div>
  <div class="grid">
    <div class="c s12"><h3>Events <small>(announcement-day total excess vs SMH; grey = filed on an earnings day, so the move mixes both)</small></h3><div id="lTbl" class="scroll"></div></div>
    <div class="c s6"><h3>Revenue guides before vs. after <small>(up to 4 releases each side, counts)</small></h3><div id="lBA" class="chart"></div></div>
    <div class="c s6"><h3>Timeline <small>(pick a company)</small></h3><div id="lTl" class="scroll"></div></div>
  </div>
</section>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D = JSON.parse(document.getElementById('data').textContent);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const pct = (x, s=true) => x == null ? 'n/a' : (s && x > 0 ? '+' : '') + (x*100).toFixed(1) + '%';
const money = x => x == null ? 'n/a' : '$' + Math.round(x).toLocaleString() + 'M';
const DISC = 'Research tool, not investment advice. "Beat / met / missed" is versus each company\'s own prior guidance. There are no Wall Street consensus estimates.';
const CFG = {displayModeBar:false, responsive:true};
const uniq = a => [...new Set(a)];
const LAY = (o={}) => Object.assign({margin:{l:10,r:10,t:10,b:40}, paper_bgcolor:'rgba(0,0,0,0)', plot_bgcolor:'rgba(0,0,0,0)', font:{family:'Segoe UI, system-ui, sans-serif', size:12}}, o);
function table(rows, cols, rowCls) {
  return '<table><thead><tr>' + cols.map(c => '<th>' + esc(c[1]) + '</th>').join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr class="' + (rowCls ? rowCls(r) : '') + '">' + cols.map(c => '<td>' + (c[2] ? c[2](r[c[0]], r) : esc(r[c[0]])) + '</td>').join('') + '</tr>').join('') + '</tbody></table>';
}
// nav + disclaimer
const ICONS = ["M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z", "M4 20V10l8-6 8 6v10h-5v-6H9v6z", "M5 21V4h11l-1 4 4 0-2 5H7v8", "M12 3v18M5 7h14M3 14l3-7 3 7a3 3 0 0 1-6 0zm12 0l3-7 3 7a3 3 0 0 1-6 0z", "M3 12h4l3-8 4 16 3-8h4", "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm5 12l5 5", "M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM2 21a7 7 0 0 1 14 0M17 11a3 3 0 1 0 0-6M22 21a6 6 0 0 0-5-6"];
const pages = [...document.querySelectorAll('.page')];
const nav = document.getElementById('nav');
pages.forEach((p, i) => {
  const ttl = p.dataset.title.replace(/^\d+\.\s*/, '');
  p.insertAdjacentHTML('afterbegin', '<h2 class="ptitle">' + esc(ttl) + '</h2><div class="disc">' + esc(DISC) + '</div>');
  const b = document.createElement('button');
  b.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="' + ICONS[i % ICONS.length] + '"/></svg><span>' + esc(ttl) + '</span>';
  b.onclick = () => { pages.forEach(x => x.classList.remove('on')); nav.querySelectorAll('button').forEach(x => x.classList.remove('on'));
    p.classList.add('on'); b.classList.add('on'); window.dispatchEvent(new Event('resize')); };
  nav.appendChild(b); if (i === 0) { p.classList.add('on'); b.classList.add('on'); }
});
// page 1
const K = D.kpi;
document.getElementById('k1').textContent = K.releases;
document.getElementById('k2').textContent = K.companies;
document.getElementById('k3').textContent = K.rev_scored;
const share = D.headline.find(h => h.question === 'P3' && h.result.startsWith('Share'));
document.getElementById('k4').textContent = (share.estimate*100).toFixed(0) + '%';
document.getElementById('k4t').textContent = 'likely range ' + pct(share.ci95_lo, false) + '–' + pct(share.ci95_hi, false) + ', n = ' + share.n;
const SP = {displayModeBar:false, staticPlot:true, responsive:true};
const SL = {margin:{l:0,r:0,t:2,b:2}, paper_bgcolor:'rgba(0,0,0,0)', plot_bgcolor:'rgba(0,0,0,0)', xaxis:{visible:false}, yaxis:{visible:false}, showlegend:false};
const qOf = d => d.slice(0, 4) + ' Q' + (Math.floor((+d.slice(5, 7) - 1) / 3) + 1);
const qs = uniq(D.react.map(r => qOf(r.filing_date))).sort();
Plotly.newPlot('k1s', [{x:qs, y:qs.map(q => D.react.filter(r => qOf(r.filing_date) === q).length), mode:'lines', line:{color:'#24476b', width:2, shape:'spline'}, fill:'tozeroy', fillcolor:'rgba(47,91,234,.10)'}], SL, SP);
document.getElementById('k1b').textContent = qs.length + ' quarters'; document.getElementById('k1t').textContent = qs[0] + ' to ' + qs[qs.length - 1];
const segs = uniq(D.react.map(r => r.segment)).filter(Boolean).sort();
Plotly.newPlot('k2s', [{type:'bar', x:segs, y:segs.map(g => uniq(D.react.filter(r => r.segment === g).map(r => r.ticker)).length), marker:{color:['#24476b', '#1f8a80', '#8b7cf6']}}], SL, SP);
document.getElementById('k2b').textContent = segs.length + ' segments';
const svs = D.rguide.filter(r => r.surprise != null).map(r => r.surprise);
const bins = []; for (let b = -4; b <= 10; b++) bins.push(b);
Plotly.newPlot('k3s', [{type:'bar', x:bins, y:bins.map(b => svs.filter(x => Math.min(Math.max(Math.floor(x * 100), -4), 10) === b).length), marker:{color:bins.map(b => b < 0 ? '#e07b39' : '#1f8a80')}}], Object.assign({}, SL, {bargap:.15}), SP);
document.getElementById('k3b').textContent = (K.rev_beat / K.rev_scored * 100).toFixed(0) + '%';
document.getElementById('k4s').innerHTML = '<div class="prog"><i style="width:' + (share.estimate * 100).toFixed(0) + '%"></i></div>';
const donut = (id) => Plotly.newPlot(id, [{type:'pie', hole:.68, sort:false, labels:['beat','met','missed'], values:[K.rev_beat, K.rev_met, K.rev_missed],
  marker:{colors:['#1f8a80', '#9aa0a6', '#e07b39'], line:{color:'#fff', width:2}}, textinfo:'none', hovertemplate:'%{label}: %{value} (%{percent})<extra></extra>'}],
  {margin:{l:0,r:0,t:0,b:0}, paper_bgcolor:'rgba(0,0,0,0)', showlegend:true, legend:{x:1.02, y:.5, font:{size:13}},
   annotations:[{text:'<b>' + K.rev_scored + '</b><br><span style="font-size:11px;color:#6B7280">guides</span>', showarrow:false, font:{size:22}}],
   font:{family:'Segoe UI, system-ui, sans-serif'}}, CFG);
donut('donut1'); donut('donut2');
document.getElementById('headTbl').innerHTML = table(D.headline, [['question','Question'],['result','What we measured'],['display','Result [likely range]'],['n','Cases (n)']], r => r.interval_excludes_zero ? 'clear' : '');
const hb = D.headline.filter(h => !(h.question === 'P3' && h.result.startsWith('Share'))).reverse();
Plotly.newPlot('headChart', [{type:'scatter', mode:'markers', x:hb.map(h=>h.estimate), y:hb.map(h=>(h.result.includes('day-20') ? 'Beat vs. met, 20 days<br><i>same company: -1.5%</i>' : h.result.includes('tradeable day-1') ? 'Raised forecast, from the open, day 1' : h.result.includes('total day-1') ? 'Raised forecast, from last close, day 1' : 'Drift after the open, 20 days')),
  error_x:{type:'data', symmetric:false, array:hb.map(h=>h.ci95_hi-h.estimate), arrayminus:hb.map(h=>h.estimate-h.ci95_lo), color:'#24476b'},
  marker:{size:10, color:hb.map(h=>h.interval_excludes_zero ? '#1f8a80' : '#9aa0a6')}, hovertext:hb.map(h=>h.display), hoverinfo:'text'}],
  LAY({margin:{l:10,r:10,t:10,b:40}, xaxis:{tickformat:'+.0%', zeroline:true, zerolinecolor:'#888'}, yaxis:{automargin:true}}), CFG);
document.getElementById('chkTbl').innerHTML = table(D.checks, [['metric','Measure'],['version','Version'],['companies','Companies'],['n_beat','n beat'],['n_met_or_missed','n met/missed'],['display','Beat minus met [likely range]']], r => r.interval_excludes_zero ? 'clear' : '');
// page 2
const sc = D.scorecard;
Plotly.newPlot('scChart', ['beat','met','missed'].map(k => ({type:'bar', orientation:'h', name:k, y:sc.map(r=>r.ticker), x:sc.map(r=>r[k]),
  marker:{color:{beat:'#1f8a80', met:'#9aa0a6', missed:'#e07b39'}[k]}})), LAY({barmode:'stack', margin:{l:50,r:10,t:10,b:40}, legend:{orientation:'h', y:-0.06}}), CFG);
document.getElementById('pooled').innerHTML = '<dl><dt>Scored</dt><dd>' + K.rev_scored + '</dd><dt><span class="pill beat">beat</span></dt><dd>' + K.rev_beat + ' (' + (K.rev_beat/K.rev_scored*100).toFixed(0) + '%)</dd><dt><span class="pill met">met</span></dt><dd>' + K.rev_met + ' (' + (K.rev_met/K.rev_scored*100).toFixed(0) + '%)</dd><dt><span class="pill missed">missed</span></dt><dd>' + K.rev_missed + '</dd></dl>';
// surprise histogram + median (n >= 10 only)
const sv = D.rguide.filter(r => r.outcome !== 'pending' && r.surprise != null).map(r => r.surprise).sort((a, b) => a - b);
const bucket = x => Math.min(Math.max(Math.floor(x * 100), -4), 10);
const bk = []; for (let b = -4; b <= 10; b++) bk.push(b);
Plotly.newPlot('hist', [{type:'bar', x:bk.map(b => (b === -4 ? '≤' : b === 10 ? '≥' : '') + (b > 0 ? '+' : '') + b + '%'), y:bk.map(b => sv.filter(x => bucket(x) === b).length),
  marker:{color:bk.map(b => b < 0 ? '#e07b39' : '#1f8a80')}, hovertemplate:'%{x}: %{y} guides<extra></extra>'}], LAY({margin:{l:40,r:10,t:10,b:60}, xaxis:{type:'category'}}), CFG);
const med = sv.length ? (sv.length % 2 ? sv[(sv.length-1)/2] : (sv[sv.length/2-1] + sv[sv.length/2]) / 2) : null;
document.getElementById('med').textContent = sv.length >= 10 ? pct(med) : 'not enough data';
document.getElementById('medN').textContent = 'above the midpoint, median of n = ' + sv.length + ' scored revenue guides';
// company track record + next release
const tickers = uniq(D.rguide.map(r => r.ticker)).sort();
const cs = document.getElementById('cSel'), ns = document.getElementById('nSel');
[cs, ns].forEach(s => { s.innerHTML = tickers.map(t => '<option' + (t === 'NVDA' ? ' selected' : '') + '>' + t + '</option>').join(''); });
const recOf = t => { const r = D.rguide.filter(x => x.ticker === t && x.outcome !== 'pending');
  const c = k => r.filter(x => x.outcome === k).length; return t + ': ' + c('beat') + ' beat, ' + c('met') + ' met, ' + c('missed') + ' missed (n=' + r.length + ')'; };
function drawCompany() {
  const t = cs.value, R = D.rguide.filter(r => r.ticker === t), q = R.map(r => r.target_quarter);
  document.getElementById('cRec').textContent = recOf(t);
  Plotly.react('cBand', [
    {x:q, y:R.map(r => r.high), mode:'lines', line:{color:'#9aa0a6', width:1, dash:'dash'}, name:'Promised: high end', hovertemplate:'promised high $%{y:,.0f}M<extra></extra>'},
    {x:q, y:R.map(r => r.low), mode:'lines', line:{color:'#9aa0a6', width:1, dash:'dash'}, fill:'tonexty', fillcolor:'rgba(36,71,107,0.12)', name:'Promised: low end', hovertemplate:'promised low $%{y:,.0f}M<extra></extra>'},
    {x:q, y:R.map(r => r.actual_value), mode:'lines+markers', line:{color:'#1f8a80', width:3}, marker:{size:8, color:R.map(r => ({beat:'#1f8a80', met:'#9aa0a6', missed:'#e07b39'})[r.outcome] || '#1f8a80')},
     name:'Delivered (actual)', text:R.map(r => r.outcome + (r.surprise == null ? '' : ', ' + pct(r.surprise) + ' vs. middle of promise')), hovertemplate:'delivered $%{y:,.0f}M<br>%{text}<extra></extra>'}],
    LAY({margin:{l:70,r:10,t:10,b:40}, yaxis:{tickprefix:'$', separatethousands:true}, legend:{orientation:'h', y:-0.15}}), CFG);
  const P = D.prices[t];
  if (P) {
    const lo = Math.min(...P.c) * 0.92, hi = Math.max(...P.c) * 1.05;
    Plotly.react('cPx', [{x:P.d, y:P.c, mode:'lines', line:{color:'#24476b', width:2.2}, fill:'tozeroy', fillcolor:'rgba(47,91,234,.08)', name:'Close', hovertemplate:'%{x}: $%{y:,.2f}<extra></extra>'},
      {x:P.rd, y:P.rc, mode:'markers', marker:{color:'#e07b39', size:9, line:{color:'#fff', width:1}}, name:'Earnings release', text:P.rl, hovertemplate:'%{text}<br>$%{y:,.2f}<extra></extra>'}],
      LAY({margin:{l:60,r:10,t:10,b:40}, yaxis:{tickprefix:'$', range:[lo, hi]}, xaxis:{type:'date'}, legend:{orientation:'h', y:-0.15}}), CFG);
    Plotly.react('cIdx', [{x:P.d, y:P.i, mode:'lines', line:{color:'#1f8a80', width:2.5}, name:t, hovertemplate:'%{x}: %{y:.0f}<extra></extra>'},
      {x:P.d, y:P.b, mode:'lines', line:{color:'#9aa0a6', width:2, dash:'dash'}, name:'SMH chip ETF', hovertemplate:'%{x}: %{y:.0f}<extra></extra>'}],
      LAY({margin:{l:50,r:10,t:10,b:40}, xaxis:{type:'date'}, legend:{orientation:'h', y:-0.18}}), CFG);
  }
  const X = D.react.filter(r => r.ticker === t);
  Plotly.react('cReact', [
    {type:'bar', name:'Total day 1', x:X.map(r => r.fiscal_period), y:X.map(r => r.total_d1_SMH), marker:{color:'#24476b'}},
    {type:'bar', name:'Tradeable day 20', x:X.map(r => r.fiscal_period), y:X.map(r => r.tradeable_d20_SMH), marker:{color:'#1f8a80'}}],
    LAY({barmode:'group', margin:{l:50,r:10,t:10,b:40}, yaxis:{tickformat:'+.0%', zerolinecolor:'#888'}, legend:{orientation:'h', y:-0.15}}), CFG);
  document.getElementById('cTbl').innerHTML = table(R, [['target_quarter','Quarter'],['low','Promised: low', money],['high','Promised: high', money],['actual_value','Delivered: actual', money],['surprise','Delivered vs. middle of promise', v => pct(v)],['outcome','Result', v => v === 'pending' ? 'pending (not reported yet)' : '<span class="pill ' + esc(v) + '">' + esc(v) + '</span>']]);
}
cs.onchange = drawCompany; drawCompany();
const GD = (dim, grp, met) => (D.group.find(r => r.view.startsWith('default') && r.dimension === dim && r.group === grp && r.metric === met) || {}).display || 'n/a';
function drawNext() {
  const t = ns.value, R = D.rguide.filter(r => r.ticker === t), op = R.filter(r => r.outcome === 'pending').pop();
  if (op) {
    const lo = op.low === op.high ? op.low * 0.995 : op.low, hi = op.low === op.high ? op.high * 1.005 : op.high;
    document.getElementById('nOpen').textContent = op.target_quarter + ': ' + money(op.low) + ' to ' + money(op.high);
    document.getElementById('nThr').textContent = 'Given with ' + op.published_in_quarter + ' results. Beat: above ' + money(hi) + '. Met: ' + money(lo) + ' to ' + money(hi) + '. Missed: below ' + money(lo) + '.';
  } else { document.getElementById('nOpen').textContent = 'No open revenue guide in the data'; document.getElementById('nThr').textContent = ''; }
  document.getElementById('nRec').textContent = recOf(t);
  const L = D.last.find(r => r.ticker === t);
  document.getElementById('nLast').textContent = L ? 'Last time, ' + L.fiscal_period + ' (filed ' + L.filing_date + '): revenue ' + (L.rev_outcome || 'not scored') + ' vs. its guide; next-quarter guide ' + (L.seq_guide_dir || 'n/a') + '; tone ' + (L.tone || 'n/a') + '.' : '';
  const S = R.filter(r => r.surprise != null);
  Plotly.react('nSurp', [{type:'bar', x:S.map(r => r.target_quarter), y:S.map(r => r.surprise), marker:{color:S.map(r => r.surprise < 0 ? '#e07b39' : '#1f8a80')}, hovertemplate:'%{x}: %{y:+.1%}<extra></extra>'}],
    LAY({margin:{l:50,r:10,t:10,b:40}, yaxis:{tickformat:'+.0%', zerolinecolor:'#888'}}), CFG);
}
const MS = [['Total day 1 vs SMH','Total day 1'],['Tradeable day 1 vs SMH','Tradeable day 1'],['Tradeable day 20 vs SMH','Tradeable day 20']];
const scen = [['Revenue vs. prior guide (P1)','beat','If revenue beats the guide'],['Revenue vs. prior guide (P1)','met','If revenue meets the guide'],['Revenue vs. prior guide (P1)','missed','If revenue misses the guide'],
  ['Next-quarter guide direction (P2)','up','If the next guide is up'],['Next-quarter guide direction (P2)','flat','If the next guide is flat'],['Next-quarter guide direction (P2)','down','If the next guide is down']];
document.getElementById('nScen').innerHTML = '<div class="sc3">' + scen.map(([d, g, l]) => '<div class="c"><h3>' + esc(l) + '</h3><dl>' + MS.map(([m, ml]) => '<dt>' + ml + '</dt><dd>' + esc(GD(d, g, m)) + '</dd>').join('') + '</dl></div>').join('') + '</div>';
ns.onchange = drawNext; drawNext();
// page 3
const G = D.group;
const fill = (id, vals, def) => { const s = document.getElementById(id); s.innerHTML = vals.map(v => '<option' + (v===def?' selected':'') + '>' + esc(v) + '</option>').join(''); return s; };
const gv = fill('gView', uniq(G.map(r=>r.view)), 'default (one-offs left out)');
const gm = fill('gMetric', uniq(G.map(r=>r.metric)), 'Tradeable day 20 vs SMH');
const gd = fill('gDim', uniq(G.map(r=>r.dimension)), 'Revenue vs. prior guide (P1)');
function drawGroups() {
  const rows = G.filter(r => r.view===gv.value && r.metric===gm.value && r.dimension===gd.value);
  const ok = rows.filter(r => r.mean != null);
  Plotly.react('gChart', [{type:'scatter', mode:'markers', y:ok.map(r=>r.group + ' (n=' + r.n + ')'), x:ok.map(r=>r.mean),
    error_x:{type:'data', symmetric:false, array:ok.map(r=>r.ci95_hi-r.mean), arrayminus:ok.map(r=>r.mean-r.ci95_lo), color:'#24476b'},
    marker:{size:11, color:'#24476b'}, hovertext:ok.map(r=>r.display), hoverinfo:'text'}],
    LAY({margin:{l:150,r:10,t:10,b:40}, xaxis:{tickformat:'+.0%', zeroline:true, zerolinecolor:'#888'}, yaxis:{automargin:true}}), CFG);
  const all = G.filter(r => r.view===gv.value && r.metric===gm.value);
  document.getElementById('gTbl').innerHTML = table(all, [['dimension','Group by'],['group','Group'],['kind','Kind'],['n','n'],['n_companies','Companies'],['display','Average [95% interval]']], r => r.kind==='exploratory' ? 'expl' : '');
}
[gv, gm, gd].forEach(s => s.onchange = drawGroups); drawGroups();
Plotly.newPlot('scatter', [{type:'scatter', mode:'markers', x:D.scatter.map(r=>r.gap_d1_SMH), y:D.scatter.map(r=>r.tradeable_d1_SMH), text:D.scatter.map(r=>r.release_label),
  hovertemplate:'%{text}<br>gap %{x:+.1%}<br>after open %{y:+.1%}<extra></extra>', marker:{size:7, color:'#24476b', opacity:.6}}],
  LAY({margin:{l:60,r:10,t:10,b:50}, xaxis:{title:'Opening gap (total day 1 minus tradeable day 1)', tickformat:'+.0%', zerolinecolor:'#888'}, yaxis:{title:'Tradeable day 1', tickformat:'+.0%', zerolinecolor:'#888'}}), CFG);
// page 4
const dsel = document.getElementById('dSel');
dsel.innerHTML = D.deep.map((r, i) => '<option value="' + i + '">' + esc(r.release_label) + '</option>').join('');
dsel.value = String(D.deep.map((r, i) => [r, i]).filter(([r]) => r.ticker === 'NVDA' && r.tradeable_d20_SMH != null && r.rev_outcome).pop()[1]);
function drawDeep() {
  const r = D.deep[+dsel.value];
  const out = r.rev_outcome ? '<span class="pill ' + r.rev_outcome + '">' + r.rev_outcome + '</span>' : 'not scored';
  document.getElementById('dSaid').innerHTML =
    '<dt>Guide given last quarter</dt><dd>' + (r.prior_low == null ? 'no earlier revenue guide' : money(r.prior_low) + ' – ' + money(r.prior_high)) + '</dd>' +
    '<dt>Delivered (revenue)</dt><dd>' + money(r.revenue_musd) + ' ' + out + '</dd>' +
    '<dt>Next-quarter guide</dt><dd>' + (r.next_q_rev_guide_low_musd == null ? 'none given' : money(r.next_q_rev_guide_low_musd) + ' – ' + money(r.next_q_rev_guide_high_musd) + ' (' + esc(r.seq_guide_dir) + ')') + '</dd>' +
    '<dt>Known before this release</dt><dd>' + r.prior_guides_scored + ' earlier guides: ' + r.prior_beat + ' beat, ' + r.prior_met + ' met, ' + r.prior_missed + ' missed</dd>' +
    '<dt>Source</dt><dd>' + (/^https:\/\//.test(r.exhibit_url) ? '<a href="' + esc(r.exhibit_url) + '" target="_blank" rel="noopener">SEC exhibit</a>' : 'n/a') + '</dd>';
  document.getElementById('dTone').innerHTML = '<dt>Tone</dt><dd>' + esc(r.tone) + '</dd><dt>Quote</dt><dd>“' + esc(r.tone_evidence) + '”</dd><dt>One-off (rule)</dt><dd>' + (r.one_off ? esc(r.one_off_description) + ' <i>(left out of the comparison groups)</i>' : 'none') + '</dd><dt>Timing</dt><dd>' + esc(r.session) + '</dd>';
  const M = [['total_d1_SMH','Total day 1'],['tradeable_d1_SMH','Tradeable day 1'],['tradeable_d20_SMH','Tradeable day 20']];
  const Gs = [['all','All other releases'],['same_rev_outcome','Same result vs. guide' + (r.rev_outcome ? ' (' + r.rev_outcome + ')' : '')],['same_guide_dir','Same guide direction' + (r.seq_guide_dir ? ' (' + r.seq_guide_dir + ')' : '')]];
  const rows = [];
  M.forEach(([m, ml]) => Gs.forEach(([g, gl]) => { const n = r[g+'__'+m+'__n']; if (n == null) return;
    const mu = r[g+'__'+m+'__mean']; rows.push({m:ml, me:pct(r[m]), g:gl, n:n, avg: mu == null ? 'not enough data' : pct(mu) + ' [' + pct(r[g+'__'+m+'__ci_lo']) + ', ' + pct(r[g+'__'+m+'__ci_hi']) + ']'}); }));
  document.getElementById('dTbl').innerHTML = table(rows, [['m','Measure'],['me','This release'],['g','Compared with'],['n','n'],['avg','Average [95% interval]']]) + '<p class="note">Day-20 values stay blank until 20 trading days have passed.</p>';
}
dsel.onchange = drawDeep; drawDeep();
// page 5
const L = D.lead, T = D.timeline;
const lco = document.getElementById('lCo');
lco.innerHTML = '<option value="">all</option>' + uniq(L.map(r=>r.ticker)).sort().map(t => '<option>' + t + '</option>').join('');
function drawLead() {
  const tier = document.getElementById('lTier').value, co = lco.value;
  const rows = L.filter(r => (!tier || r.tier===tier) && (!co || r.ticker===co));
  document.getElementById('lTbl').innerHTML = table(rows, [['ticker','Company'],['filing_date','Filed'],['tier','Tier'],['summary','Change'],['announce_total_d0_SMH','Day 0', v=>pct(v)],['announce_total_d1_SMH','Day 1', v=>pct(v)]], r => r.announce_confounded_by_earnings ? 'expl' : '');
  const k = ['beat','met','missed'];
  Plotly.react('lBA', k.map(o => ({type:'bar', name:o, x:['Before','After'], y:[rows.reduce((a,r)=>a+r['before_'+o],0), rows.reduce((a,r)=>a+r['after_'+o],0)], marker:{color:{beat:'#1f8a80',met:'#9aa0a6',missed:'#e07b39'}[o]}})),
    LAY({barmode:'stack', margin:{l:40,r:10,t:10,b:40}, legend:{orientation:'h'}}), CFG);
  const tl = co ? T.filter(r => r.ticker===co) : [];
  document.getElementById('lTl').innerHTML = co ? table(tl, [['date','Date'],['kind','Kind', (v,r) => r.kind.startsWith('leadership') ? '<b>'+esc(v)+'</b>' : esc(v)],['detail','Detail', (v,r) => r.kind.startsWith('leadership') ? '<b>'+esc(v)+'</b>' : esc(v)]]) : '<p class="note">Pick a company above to see its releases and leadership changes in order.</p>';
}
document.getElementById('lTier').onchange = drawLead; lco.onchange = drawLead; drawLead();
</script></body></html>
"""


def build() -> str:
    data = json.dumps(load()).replace("<", "\\u003c")
    # Inline the local copy so the preview works offline; fall back to the CDN if it is missing.
    if PLOTLY_LOCAL.exists():
        tag = "<script>" + PLOTLY_LOCAL.read_text().replace("</script", "<\\/script") + "</script>"
    else:
        tag = f'<script src="{PLOTLY_CDN}"></script>'
    return HTML.replace("__DATA__", data).replace("__PLOTLY__", tag)


def main() -> None:
    OUT.write_text(build())
    print(f"Wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB). Open it in a browser.")


if __name__ == "__main__":
    main()
