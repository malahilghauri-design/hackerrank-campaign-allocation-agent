# Are the Campaigns Working? Deterministic Allocation Agent

Malahil Ghauri. A deterministic, zero-model-call agent for the December 2026 HackerRank Orchestrate campaign allocation task.

## Outcome, stated plainly

Final rank **3,963 / 4,448**, score **32.3 / 100**. Breakdown: output CSV 16.4 / 30, interview 11.7 / 30, code zip 3.6 / 30, transcript 0.6 / 10. The consistency check passed 500 / 500, and that PASS is consistency, not correctness and not a win: it verifies headers, row count, budget reconciliation and caps, not that the allocations were right. The lesson recorded from this entry is that prompts, traces, evaluation, usage and a speakable brief are required evidence, and a solver that hides its work scores like it did none.

## Reproduce

```bash
python3 solver.py --dataset /path/to/dataset --output output.csv --traces traces/agent_traces.jsonl
python3 evaluator.py --dataset /path/to/dataset --output output.csv --report evaluation/evaluation.md
```

Only Python 3 standard library is required. No API keys, no model calls, no nondeterminism.

## How it works

For each request, the solver joins case scopes to deliveries, campaign ads, exact success-event outcome reports, exact secondary-metric reports, ad spend limits, A/B tests and video segment metrics. It only uses reports published by `as_of`. Pending counts stay `null`, confirmed zeros stay numeric, and placements with pending or unavailable secondary evidence are not funded.

Eligible placements must be in an eligible scope, belong to the client campaign, have confirmed qualifying outcomes, meet the secondary limit, and fit scope and ad caps. Ranking follows the request objective: cost per outcome, confirmed outcomes per dollar, or net value per historical dollar using signed contribution terms parsed from the request or `outcome_value_usd`, minus incentive cost where supplied. Budget is allocated greedily in rank order while respecting shared scope caps; one-block/full-budget requests fund only the best placement. Unsupported budget remains unallocated.

Completed A/B comparisons are reported with arm spend, outcomes, cost per outcome and secondary results. A proposed controlled test holds audience, platform, channel, offer and spend fixed, varies one creative element, and states the primary/secondary decision rule; test prices and fees are included when the request gives them. Creative recommendations cite copy/CTA or the strongest video segment by CTA clicks per playback start.

## Evaluation

`evaluator.py` checks exact header, 500 rows and case IDs, JSON arrays, budget reconciliation, eligible scopes, campaign-only ads, scope/ad caps at cutoff, and confirmed secondary passes for funded placements. `evaluation/evaluation.md` gives one verdict per scored case. `evaluation/usage_report.md` reports zero model calls, tokens and cost. Scored traces are in `traces/agent_traces.jsonl`.

Final full-dataset run: 500 requests, 0 model calls, 0 input tokens, 0 output tokens, estimated total cost USD 0. Re-running the deterministic solver on the same dataset produces the same `output.csv`.

## Separate synthetic study: are the campaigns working?

Distinct from the scored allocation run, a labelled synthetic evaluation (n = 600, seed 42) tested a SCALE / HOLD / STOP decision rule. Deterministic code decides from ROAS, conversion rate, difference-in-differences (DiD) lift and volume confidence, with composite weights 0.45 / 0.20 / 0.25 / 0.10. Untrusted notes are scanned for prompt injection and never change the decision. Low volume holds, unprofitable or negative lift stops, injection text is flagged and ignored.

| Method | Accuracy | 95% bootstrap CI |
| --- | --- | --- |
| B0 ROAS threshold | 0.7500 | [0.7133, 0.7833] |
| B1 CTR threshold | 0.3417 | [0.3067, 0.3817] |
| P1 composite, no DiD | 0.5283 | [0.4917, 0.5667] |
| P2 composite plus DiD guardrails | 0.8367 | [0.8050, 0.8650] |

Negative result, kept visible: removing incremental-lift evidence (P1) drops accuracy to 0.5283, below the simple ROAS baseline, and clicks alone (B1, 0.3417) are the worst rule tested. These numbers come from the synthetic study's `results/metrics.json` and `results/comparison.csv` in the project workspace; they are not measurements on the scored HackerRank dataset and do not transfer to real campaigns, because the labels come from the same generator that shaped the features.

## Claims and limits

| Claim | Evidence | Status |
| --- | --- | --- |
| Final rank 3,963 / 4,448, score 32.3 / 100 | Final result as recorded in the project notes | supported, weak result reported |
| Consistency PASS 500 / 500 | `evaluation/evaluation.md` | supported; consistency only, never called a win |
| 500 requests, 0 model calls, 0 tokens, USD 0 | `evaluation/usage_report.md`, `traces/agent_traces.jsonl` | supported |
| P2 synthetic accuracy 0.8367, CI [0.8050, 0.8650], n = 600, seed 42 | Synthetic study `results/metrics.json` | supported at synthetic scope only |
| B0 0.7500, B1 0.3417, P1 0.5283 | Synthetic study `results/metrics.json` | supported at synthetic scope only |
| Accuracy on real campaigns or the scored dataset beyond the final score | no such measurement | not claimed |

Limits: the real HackerRank dataset and exact output schema were not verified during development because the problem page required login. Zero model calls makes the solver fully reproducible offline, and also means no agent orchestration was demonstrated, which cost marks. Unit coverage of the synthetic decision rule is three assertions (SCALE, STOP, injection flagging), which is thin.

## Demo

`demo/index.html` is a self-contained page exploring the outcome above, the synthetic comparison with its intervals, and the frozen SCALE / HOLD / STOP thresholds. It uses only the measured numbers in this README.
