# Metrics

Every number in this repo has a definition, a formula, and a file it comes from. If a number cannot be
recomputed from `compliance_eval_agent/results/*_summary.json` or `compliance_eval_agent/traces/`, it
does not belong in a headline.

## The metric tree

**North star: correct decisions that were also earned.** A decision counts only if the outcome matches
the label, the risk level matches, no critical trap was missed, and the decision followed a policy
lookup that returned the rules it cited. A label that matches for the wrong reason is not a win.

**Guardrail metrics** (must not regress): critical misses, false approvals, false rejections, automatic
stops, latency, marginal cost.

**Diagnostic metrics** (explain a change): path failures, model calls per case, gate fires, rationale
judge score.

## Definitions

| Metric | Formula | Source | Current | Blind spot |
| --- | --- | --- | --- | --- |
| Decision accuracy | correct outcomes / cases | `summary.decision_accuracy` | 1.000 (10/10) | Ten cases; one flip moves 0.1 |
| Risk accuracy | correct risk levels / cases | `summary.risk_accuracy` | 1.000 (10/10) | Same |
| Critical misses | critical traps not escalated or rejected | `summary.critical_failures` | 0 | Four traps only |
| Contract failures | malformed or missing decision fields | `summary.contract_failures` | 0 | Schema-level only |
| Path failures | decisions without a grounded lookup | `summary.trajectory_failures` | 0 | Does not judge whether the right rule was retrieved |
| Automatic stops | cases blocked or retried by the harness | `summary.guardrail_stops` | 0 | A stop can be correct behaviour; it is a cost signal, not a quality signal |
| Model calls per case | model-side events / cases | traces | 1.0 | Counts calls, not tokens |
| Latency per decision | suite runtime / cases | `summary.runtime_seconds` | 40.1 s | One machine, one model |
| Marginal cost per decision | API spend / decisions | n/a | 0 (local model) | Excludes hardware and electricity |
| Rationale quality | mean of the 1-5 judge scores | `summary.mean_judge_score` | 4.5 | Local judge, one run |
| Repeat agreement | post-`v5` runs at 10/10 | summaries | 4 of 4 | `temperature: 0`, no seed: not a distribution |
| Human escalation rate | escalated / submissions | n/a | unmeasured | No production traffic |

## What the numbers were designed to catch

**The path metric caught the defect accuracy hid.** v1 scored 9/10 while four cases decided without the
evidence they claimed. Adding the path check is why v3 could be judged honestly: its 9/10 came with five
path failures, and the gate that produced it was deleted.

**The stop count caught a false story.** The first v3 run showed ten stops and a 2/10. It read as a gate
spending the budget. The traces showed every model call failing with an HTTP 500 and the agent falling
back; two cases passed because the fallback matched the label. The stop count was measuring the outage.

**Runtime caught a feature that did not pay.** The gate cost 648.8 s of blocked-answer latency and took
the suite from 401.3 s to 2,139.8 s, for no correct decision over the version that replaced it.

## Reading the headline honestly

- 10/10 is 10 cases. One case per slice means a single flip changes a slice between 0.0 and 1.0. It is a
  smoke test.
- 1.000 decision and risk accuracy come from a deterministic rubric, not a human panel.
- 4.5/5 rationale quality comes from a local 1-5 judge on a separate run. Two of the ten rationales
  scored 3 because of prose defects the deterministic checks pass.
- Four repeat runs at 10/10 measure repeat variance under `temperature: 0`. They are not a sampling
  distribution, and no seed flag exists to produce one.
- Zero marginal API cost is true because the model runs locally. Hardware and time are not free.

## The two metrics this project does not have

**Human escalation rate.** The product routes a risky class to people. Whether that is sustainable
depends on how often it happens and how often the reviewer agrees. Neither can be measured without
traffic. It is the first metric the roadmap adds.

**Cost per decision in money.** A local model has no per-call price, but it has a latency cost (40.1 s)
and a hardware cost that is not allocated anywhere. A real pilot would need both before anyone could
call this cheaper than a reviewer's time.

## Reproducing a number

```bash
cd compliance_eval_agent
python3 run_tests.py --run-name full_v5     # writes results/full_v5_<ts>.jsonl + summary
python3 compare_runs.py results/<a>.jsonl results/<b>.jsonl
python3 view_traces.py --run full_v5 --case tc_06
```

The committed summaries are the source of truth. The README and the case study are checked against them
by the test suite on every CI run, so a figure cannot drift in one document without failing the build.

Summaries record absolute `results_path` and `trace_path` values from the machine that produced them, so
the paths inside the JSON will not match your checkout. Resolve the files by name inside
`compliance_eval_agent/results/` and `compliance_eval_agent/traces/`; the tests do exactly that.

---

**Related:** [README](../README.md) · [PRD](PRD.md) · [Decision log](DECISION_LOG.md) ·
[Roadmap](ROADMAP.md) · [Technical appendix](../compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md)
