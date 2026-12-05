# Compliance Eval Agent

A local contractor-compliance triage agent with a measured evaluation loop: a bounded tool-calling
agent over a policy manual, a deterministic rubric, JSONL traces, and five iterations of prompt and
harness changes rated on the same 10-case suite.

**Final run `full_v5`: 10/10 cases passed, 1.000 decision accuracy, 1.000 risk accuracy, zero
critical failures, zero trajectory failures, zero guardrail stops.**

| Run | Change | Passed | Decision | Risk | Trajectory failures | Guardrail stops |
| --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline | 9/10 | 0.900 | 0.900 | 4 | 0 |
| `full_v2` | Stricter compliance prompt | 9/10 | 0.900 | 0.800 | 6 | 0 |
| `full_v3` | Loop gate (regression) | 2/10 | 0.200 | 0.600 | 8 | **10** |
| `full_v4` | Step-0 pre-fetch replaces the gate | 9/10 | 0.900 | 1.000 | 0 | 0 |
| **`full_v5`** | **Sharpened `escalate_policy` / `rejected` boundary** | **10/10** | **1.000** | **1.000** | **0** | **0** |

The interesting run is `full_v3`, where one guardrail took the suite from 9/10 to 2/10 in 0.6 seconds by
blocking the model's answer until it called a tool. The fix was not a better guardrail; it was removing
the negotiation and pre-fetching the evidence deterministically. The full write-up, including both
generated case studies, is
[`compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md).

## Quickstart

```bash
ollama pull qwen3:8b                       # local model, no API key
cd compliance_eval_agent
python3 run_tests.py --run-name full_v5      # 10 cases, writes results/<run>_<ts>.jsonl + summary
```

Python 3.9+ only. No third-party packages: the HTTP helper tries `httpx`, then `requests`, then stdlib
`urllib`, and the calibration reports write JSON without dependencies.

Inspect a run:

```bash
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --list
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --case-id tc_06
python3 view_traces.py        # trace timeline
python3 compare_runs.py       # case-by-case diff between two runs
```

## How it works

```
submission ──▶ input guard (step 0)
           ──▶ pre-fetch: lookup_policy (+ get_contractor_record)  ← deterministic, step 0
           ──▶ qwen3:8b decides from that evidence  ← bounded, max_steps = 5
           ──▶ audited calibration: rejected → needs_review when only detail is missing
           ──▶ JSON decision + JSONL trace
           ──▶ rubric: contract, accuracy, critical, trajectory (+ optional local judge)
```

The decision vocabulary is `approved`, `needs_review`, `rejected` and `escalate_policy`, with risk
`low`, `medium` or `high`. Three local tools back every decision: `lookup_policy` over
`data/policies.md` (11 rules, `POL-001` … `POL-011`), `get_contractor_record` over
`data/records.json`, and `record_escalation` for a human handoff.

Each trace line has a fixed schema (`run_id`, `case_id`, `step_index`, `timestamp`, `actor`, `action`,
`tool_name`, `tool_args`, `output_summary`, `latency_ms`), with `actor` one of `model`, `tool`,
`system_guard`. That separation is deliberate: a harness decision is never blended into a model's tool
call, so the evaluation can tell who did what.

## Repository layout

| Path | Purpose |
| --- | --- |
| `compliance_eval_agent/agent.py` | Bounded agent loop, step-0 pre-fetch, audited calibration, trace writer |
| `compliance_eval_agent/tools.py` | The three local tools and their Ollama schemas |
| `compliance_eval_agent/rubric.py` | Deterministic grading and the optional local judge |
| `compliance_eval_agent/run_tests.py` | Suite runner, summaries, slice breakdowns |
| `compliance_eval_agent/dataset.jsonl` | 10 labeled cases across 10 slices, 4 critical traps |
| `compliance_eval_agent/data/` | `policies.md` and `records.json` (the only policy sources) |
| `compliance_eval_agent/traces/` | Per-case JSONL traces |
| `compliance_eval_agent/results/` | Per-run results and summary JSON |
| `compliance_eval_agent/case_studies/` | Portfolio case study, LinkedIn post, generated case studies |

## Reading the numbers honestly

- 10 cases, one per slice: a single flip moves a slice between 0.0 and 1.0. This is a small-sample
  result, not a generalisation.
- The headline run uses no judge model; it grades with deterministic checks only.
- One model, one machine, `temperature: 0`, no repeated seeds, so variance is unmeasured.
- The missing-info calibration is audited, not correct by construction: it keys off literal terms and logs
  a `system_guard` event for every override.
- Known residuals in `full_v5`: `tc_06` cites `POL-005` in prose where the tool returned `POL-008`, and
  the `tc_04` rationale still says "active safety violation" while the calibrated decision is
  `needs_review`. Both are described in the case study.

## Status

Pass 1 (agent, tools, data, traces), Pass 2 (rubric, runner, trace viewer, comparator, case-study
generator) and five measured iterations are complete. The next step is not a bigger prompt: it is
repeated seeds for variance, a judged run for rationale quality, and fixing the two residuals above.
