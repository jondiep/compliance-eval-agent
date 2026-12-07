# Compliance Eval Agent

[![tests](https://github.com/jondiep/compliance-eval-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/jondiep/compliance-eval-agent/actions/workflows/tests.yml)

## Executive PM Summary

**Problem & Goal:** Automate contractor-compliance triage safely — a bounded, tool-calling agent that turns
a submission into one auditable decision (`approved`, `needs_review`, `rejected`, `escalate_policy`) with
measured accuracy, JSONL traces and unit tests instead of an unauditable chat.

- **Architecture discovery:** Replacing reactive guardrail loops (`full_v3_clean`) with deterministic
  Step-0 pre-fetching, then sharpening the decision boundary (`full_v4` → `full_v5`), cut runtime ~81%
  (2,139.8 s → 401.3 s), reduced model calls 64% (28 → 10) and left zero ungrounded `cited_sources`
  (5 → 0 cases).
- **Evaluation & reliability:** Five measured iterations ending at 10/10 decision and risk accuracy, a
  4.5/5 LLM-judge rationale score on a separate judged run, backed by committed JSONL traces and 52 CI
  unit tests.
- **Human-in-the-loop governance:** `system_guard` overrides stay separate from `model` tool calls, and
  missing-detail edge cases calibrate to `needs_review` instead of false rejections.

**Full PM case study:** [Guardrail Triage — From a 2/10 Regression to 10/10](compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md)

A local contractor-compliance triage agent with a measured evaluation loop: a bounded tool-calling
agent over a policy manual, a deterministic rubric, JSONL traces, five iterations of prompt and harness
changes rated on the same 10-case suite, and one clean re-measurement of the v3 gate after its first run was
lost to an Ollama HTTP 500.

**Final run `full_v5`: 10/10 cases passed, 1.000 decision accuracy, 1.000 risk accuracy, zero
critical failures, zero trajectory failures, zero guardrail stops.**

Repo: <https://github.com/jondiep/compliance-eval-agent> · history is one commit per iteration, and
[`CHANGELOG.md`](CHANGELOG.md) documents each change (source snapshots before `full_v5` were not
preserved, so the source here is the final state).

| Run | Change | Passed | Decision | Risk | Trajectory failures | Guardrail stops | Runtime |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline | 9/10 | 0.900 | 0.900 | 4 | 0 | 1,034.1 s |
| `full_v2` | Stricter compliance prompt | 9/10 | 0.900 | 0.800 | 6 | 0 | 661.1 s |
| `full_v3` | Loop gate (run hit an Ollama 500) | 2/10 | 0.200 | 0.600 | 8 | **10** | 0.6 s |
| `full_v3_clean` | The same gate, re-run with a working model | 9/10 | 0.900 | 1.000 | 5 | 1 | 2,139.8 s* |
| `full_v4` | Step-0 pre-fetch replaces the gate | 9/10 | 0.900 | 1.000 | 0 | 0 | 710.8 s |
| **`full_v5`** | **Sharpened `escalate_policy` / `rejected` boundary** | **10/10** | **1.000** | **1.000** | **0** | **0** | 401.3 s |

\* `full_v3_clean`'s 2,139.8 s is what the runner measured. The summary's own `started_at`/`finished_at`
window is 52m25s, 16.8 minutes longer, because the machine slept mid-run (the session disconnected during
it), so the wall clock and the measured timer disagree.

The interesting run is `full_v3`: it reads as one guardrail taking the suite from 9/10 to 2/10 in 0.6
seconds, but its traces show every Ollama call failing with `HTTPError: 500` and the agent falling back
to `needs_review/high` on each case. So `full_v3_clean` re-runs the gate against a working model, and the
cost is plain: 8 of the 10 cases were blocked once at step 1, the suite made 28 model-side calls instead of
10, took 2,139.8 s instead of 401.3 s, produced 5 ungrounded citations, and finished 9/10 after one
blocked case's follow-up call timed out and fell back. The gate added no correct decision over v4 (9/10)
and scored worse than v5 (10/10, one call per case). The fix was not a better guardrail; it was removing
the negotiation and pre-fetching the evidence deterministically. The full write-up, including both
generated case studies, is
[`compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md).

### Repeatability and the judge

| Run | Passed | Decision | Risk | Traj. fail | Stops | Judge mean |
| --- | --- | --- | --- | --- | --- | --- |
| `full_v5` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_judged` | 10/10 | 1.000 | 1.000 | 0 | 0 | **4.5** |
| `full_v5_seed1` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_seed2` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_seed3` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |

Four post-`v5` runs reproduced 10/10 (range 10-10, decision and risk 1.000). The runner sets
`temperature: 0` and exposes no sampling seed, so these are repeat runs, not a sampling distribution —
stated rather than dressed up.

The judge (1-5) scored `[4, 5, 5, 3, 5, 5, 3, 5, 5, 5]`. Both 3s are the rationale defects below:
`tc_04` applies the expired-credential rule to a missing-certification case, and `tc_07` invokes a
"contradiction rule" that its tool call never returned.

## Demo

A 39 s recording of the four claims, with real output:

```bash
asciinema play compliance_eval_agent/case_studies/demo.cast   # or upload the file to asciinema.org
```

[`case_studies/demo.txt`](compliance_eval_agent/case_studies/demo.txt) is the same session as plain text if
you would rather read it than play it.

1. `run_tests.py --case-id tc_06 --run-name demo` → `pass=yes dec=escalate_policy/high
   exp=escalate_policy/high steps=1`: one model call for the case.
2. `view_traces.py --run demo --case tc_06` → the pre-flight `lookup_policy` at step 0, then the model's
   `final_answer`.
3. `compare_runs.py` (v4 → v5) → `tc_06` goes `rejected/high` → `escalate_policy/high`, `False->True`,
   `improvements tc_06`, `regressions none`.
4. `compare_runs.py` (v5 → full_v3_clean) → `tc_07` is `broke`, passed `10 -> 9`, trajectory `0 -> 5`,
   stops `0 -> 1`; the same step prints the gate's cost (28 model calls against v5's 10, gate fired in
   8 of 10 cases) and then renders `full_v3`'s trace, which is an outage (`HTTPError: 500`), not the
   gate.

The 39 s is real: `demo.txt` logs step 1's single model call at 39,260 ms. The cast stores a 1.5 s idle-time
limit, so playback skips that pause instead of sitting through it, and its timestamps stay the recorded
ones.

The four commands are in `compliance_eval_agent/case_studies/demo.sh`; re-record the cast with
`asciinema rec -c "bash compliance_eval_agent/case_studies/demo.sh" compliance_eval_agent/case_studies/demo.cast`.

## Quickstart

```bash
python3 -m unittest discover -s compliance_eval_agent/tests -v   # 52 tests, no model needed
ollama pull qwen3:8b                                          # local model, no API key
python3 compliance_eval_agent/run_tests.py --run-name full_v5 # 10 cases; writes results/<run>_<ts>.jsonl + summary
```

Python 3.9+ only. No third-party packages: the HTTP helper tries `httpx`, then `requests`, then stdlib
`urllib`, and the calibration reports write JSON without dependencies.

Inspect a run:

```bash
cd compliance_eval_agent
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --list
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --case-id tc_06
python3 view_traces.py --run full_v5 --case tc_06   # trace timeline (newest match)
python3 compare_runs.py results/full_v4_20261205T171740_248821Z.jsonl results/full_v5_20261205T173311_331571Z.jsonl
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
- `v2`'s risk drop to 0.800 is `tc_09` (`needs_review/high`); `tc_04` was `rejected/high` in `v1`
  and `v2`, and it is `needs_review/medium` in every clean run since: `v3_clean` answers it directly,
  while `v4` and `v5` reach it through the audited harness calibration.
- `full_v3_clean` re-measures the v3 gate because the first run was an Ollama outage, not the gate. The v3
  source snapshot was not preserved, so the gate was rebuilt temporarily on the v5 source, and `agent.py`
  was restored byte-for-byte afterwards (`git diff` empty). It is the gate on the final prompt, not the
  whole v3 file.
- In `full_v3_clean` the blocked answer's latency is logged on the gate event: 648.8 s of the 2,139.8 s
  (10.8 min) is waiting on answers the gate rejected. The single stop is a follow-up Ollama timeout on
  `tc_07`, not the gate itself.
- The headline run grades with deterministic checks only; the judged run adds a local 1-5 score (mean 4.5).
- Repeats agree (four extra runs, all 10/10), but `temperature: 0` and no seed flag mean this is not a
  sampling distribution: one model, one machine and 10 cases still bound the claim.
- The missing-info calibration is audited, not correct by construction: it keys off literal terms and logs
  a `system_guard` event for every override.
- Known residuals in `full_v5`: `tc_06` cites `POL-005` in prose where the tool returned `POL-008`; the
  `tc_04` rationale says "active safety violation" while the calibrated decision is `needs_review`; and
  `tc_07`'s pre-fetch query (`harness fall-protection`) matched no rule because the submission says
  "fraying" while the topic list only has "frayed", so its rationale names a rule it never saw. All three
  are described in the case study.

## Tests and CI

The grader is the product, so it is tested like one: 52 deterministic `unittest` cases cover citation
grounding, the missing-info calibration matrix, the pre-fetch query, the trace schema, the step
budget, the committed case studies, the benchmark and repeatability tables here and in the portfolio
study, the study's judge scores, model-call count and gate cost, and the demo transcript's figures.
They use only the stdlib and never call a model:

```bash
python3 -m unittest discover -s compliance_eval_agent/tests -v   # 52 tests, ~0.01 s
```

`.github/workflows/tests.yml` runs `py_compile` on every module plus that suite on Python 3.9, 3.10,
3.11 and 3.13 (3.9 runs on the 22.04 image, because `setup-python` has no 3.9 build for
`ubuntu-latest`/26.04 yet). No Ollama and no model downloads in CI, so grading the grader stays fast
and hermetic.

## Status

Pass 1 (agent, tools, data, traces), Pass 2 (rubric, runner, trace viewer, comparator, case-study
generator), the portfolio layer (README, CHANGELOG, LICENSE, tests, CI) and five measured iterations are
complete. Known next step: repeated runs for variance and a judged run for rationale quality (the two
residuals above are documented, not hidden).
