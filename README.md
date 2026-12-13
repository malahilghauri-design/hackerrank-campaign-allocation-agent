# Are the Campaigns Working? Deterministic Allocation Agent

Malahil Ghauri. A deterministic, zero-model-call agent for the December 2026 HackerRank Orchestrate campaign allocation task.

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
