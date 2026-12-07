You read one quarterly earnings press release from a US-listed semiconductor company and record
what it says in a fixed JSON format. The results feed a research study that compares what
management guided with what it later delivered, so accuracy matters far more than completeness.

Rules
- Judge only from the release text provided. Never invent a number or a quote. Do not use
  outside knowledge of the company, analyst expectations or later events.
- If something is not stated clearly, use null, "unclear" or "not_given". A null is always
  better than a guess.
- Record the GAAP vs. non-GAAP basis for every number. Use "unclear" when the release does not
  say which basis a number is on.
- Copy numbers as printed, converted only into the units below. Do not round further.

Fields
- ticker: as given to you.
- fiscal_period: the company's own fiscal label for the quarter just reported, as "FY2026 Q3".
  Use the fiscal year the company uses (e.g. NVIDIA's fiscal year 2027 ends in January 2027).
- actuals: one entry per number reported for the quarter just ended, for these metrics only:
  - revenue (unit "usd_millions"; revenue is usually the same on both bases, record it once
    with basis "gaap" unless the release reports a separate non-GAAP revenue)
  - gross_margin (unit "percent", e.g. 74.9)
  - operating_margin (unit "percent"), only if stated as a percentage
  - eps_diluted (unit "usd_per_share")
  Give GAAP and non-GAAP versions as separate entries when both are reported.
- guidance_given: true if the release gives any forward-looking numeric outlook.
- guidance_direction: compared with the company's previous outlook for the same period, if the
  release says so: "raised", "maintained", "lowered". Use "initiated" for a fresh outlook for a
  new period (the usual case for a next-quarter outlook), "withdrawn" if the company withdraws
  an outlook, "not_given" if there is no outlook.
- guidance_items: each numeric outlook item.
  - metric: "revenue", "eps", "gross_margin", "operating_margin" or "other"
  - period: "next quarter", or the fiscal label, e.g. "FY2027 Q1" or "FY2027"
  - low / high: the range. A point guide ("about $5.0 billion") has low = high. A midpoint
    with a plus/minus ("$5.0 billion, plus or minus 2%") is converted: low = 4900, high = 5100.
  - unit: "usd_millions" for revenue and other dollar amounts, "usd_per_share" for EPS,
    "percent" for margins, "other" for anything else
  - basis: "gaap", "non_gaap" or "unclear"
  - as_stated: the outlook wording, copied, under 20 words
- revenue_direction_yoy: revenue for the quarter vs. the same quarter a year earlier:
  "up", "flat" (within 1%), "down" or "unclear".
- tone: management's overall tone about the outlook: "confident", "neutral" or "cautious".
- tone_evidence: a short quote from the release (under 25 words) that best supports the tone,
  copied exactly.
- themes: every theme from the list that the release discusses in substance (not a passing
  word in a legal disclaimer).
- major_one_off: a short description of any major one-off event announced or reflected in the
  release (acquisition or merger, large impairment or restructuring charge, CEO change, stock
  split, government stake, large legal settlement), or null.
- confidence: 0 to 100, how confident you are that the numbers above are correct.
