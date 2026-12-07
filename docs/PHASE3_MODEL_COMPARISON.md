# Phase 3: model comparison (prompt v1, 30 pilot releases)

Run 2026-11-30. Both models read the same 30 releases (3–4 per pilot company). Every field where
they disagreed was checked against the release text; where they agreed, the shared answer is the
reference (Phase 6 hand-check by Chris will also test those).

## Accuracy by field group

| Field group | n | Models agree | Haiku 5.5 | Sonnet 5.5 |
|---|---|---|---|---|
| Actuals (revenue, margins, EPS) | 188 | 96% | 100% | 96% |
| Next-quarter guidance numbers | 218 | 96% | 98% | 98% |
| Fiscal period | 30 | 100% | 100% | 100% |
| Guidance direction | 30 | 100% | 100% | 100% |
| Revenue direction y/y | 30 | 100% | 100% | 100% |
| Tone (judgment) | 30 | 87% | 87% | 100% |
| Major one-off flag | 30 | 77% | 80% | 97% |
| Themes (exact set) | 30 | 10% | see below | see below |

## What the errors actually were
- **Haiku, guidance (serious):** NVIDIA guided gross margin "71.8% plus or minus 50 basis
  points". Haiku recorded 71.8–71.8, dropping the range. The prompt asks for the plus/minus
  to be converted. A wrong guidance range directly distorts a said-vs-delivered score.
- **Sonnet, actuals (harmless):** Texas Instruments prints gross and operating profit in
  dollars, not as a percentage. Sonnet calculated the margin (correctly, e.g. 57.9%) although
  the prompt says to record a margin only if printed. Haiku left it blank, as instructed.
- **Sonnet, guidance (label only):** TI's EPS outlook does not say GAAP or non-GAAP. Sonnet
  labeled it GAAP (factually true: TI reports only GAAP); the prompt rule says "unclear". Numbers
  identical.
- **Themes:** Haiku tagged 134 themes vs. Sonnet's 111. Spot check of Haiku-only tags: most
  came from the legal disclaimer at the end of the release (e.g. "export controls", "supply")
  or had no matching wording at all (e.g. "pricing" with zero mentions). The prompt says to
  ignore disclaimer boilerplate. Sonnet's extra tags were mostly inventory and buybacks, which
  the releases do discuss.
- **One-offs:** Haiku flagged small tax items ($5–25M) as major and missed a 10-for-1 split.
- **Tone** is a judgment call; Haiku leaned "confident" where evidence was neutral.

## Cost
Both fit the project's budget; Haiku is about 20x cheaper per release.

## Recommendation
Sonnet 5.5. It made no number-reading mistakes that change a result, it follows the
"ignore the legal disclaimer" rule for themes, and the full run fits the budget. Haiku is 20x cheaper but its guidance-range
and theme errors are exactly the kind that would bias the credibility scores.
Prompt v2 fix either way: allow calculating a margin from printed dollars (or keep forbidding it
consistently), and tell the model that a company that reports only GAAP figures is "gaap".
