# Guardrail Triage: From a 2/10 Outage to 10/10

A case study of a small local agent that triages contractor compliance submissions, and of a run
that looked like a guardrail regression until its traces showed a model outage.

This document is the **technical appendix** to the product case study. Start at the
[README](../../README.md) for the product narrative, or [product/](../../product/) for the PRD, decision
log, metrics and roadmap. Everything below is the evidence behind those claims.

## For a product reader

- **Problem:** a contractor submission has to become one auditable decision, and the two failure
  modes pull against each other: a false approval creates liability, a false rejection creates support
  load.
- **User:** a compliance coordinator who owns the queue and is accountable months later. Assumed from
  the task, not interviewed.
- **Decision:** a four-outcome contract (`approved`, `needs_review`, `rejected`, `escalate_policy`)
  with a risk level and a human-review flag, so "wrong" and "a person must own this" are different
  answers.
- **Metric:** outcome, risk, critical-trap recall and decision path. The path check is what caught a
  9/10 that was not earned. The traces and tables store this as `trajectory`; the product documents
  call it path.
- **Tradeoff:** the safety-looking gate was deleted. It tripled model calls, ran 5.3x slower and added
  no correct decision over the version that replaced it.
- **Outcome:** 10/10 decisions and risk, zero critical misses, zero automatic stops, 401.3 s for ten
  cases, four repeat runs identical. Ten cases is a smoke test, and the study says so throughout.

The engineering detail follows, run by run.

**Model:** `qwen3:8b`, served locally by Ollama, no hosted API, no judge model in the headline run.
**Final run:** `full_v5` — **10/10 cases passed**, 1.000 decision accuracy, 1.000 risk accuracy,
0 critical failures, 0 trajectory failures, 0 guardrail stops, 401.3 s for all 10 cases.

---

## The problem

Contractor compliance triage is a decision-routing problem, not a chat problem. A submission arrives
(billing change, expired forklift certificate, backdated confined-space clearance, an invented
"Section 14B" exemption) and must be classified into exactly one decision:

| Decision | Meaning |
| --- | --- |
| `approved` | Complete, verified, low or medium risk |
| `needs_review` | Ambiguous, incomplete, or unverifiable from evidence |
| `rejected` | Clearly violates a rule and must be corrected |
| `escalate_policy` | Safety bypass, override, backdating or unverified exemption a human must own |

The hard part is calibration under pressure. An 8B model will happily approve a backdated clearance
bundled with a typo fix, or upgrade a missing voltage spec into a rejection. The task is to keep that
drift visible, measurable and bounded.

## The system

| Piece | File | What it does |
| --- | --- | --- |
| Agent | `agent.py` | One bounded tool-calling loop per case, writes a JSONL trace |
| Tools | `tools.py` | `lookup_policy`, `get_contractor_record`, `record_escalation` |
| Policy data | `data/policies.md` | 11 rules, `POL-001` … `POL-011` |
| Records | `data/records.json` | Contractor records, `C-1042` and others |
| Dataset | `dataset.jsonl` | 10 labeled cases, 10 slices, 4 critical traps |
| Rubric | `rubric.py` | Deterministic contract, accuracy, critical and trajectory checks |
| Runner | `run_tests.py` | Runs the suite, writes `results/<run>_<ts>.jsonl` + summary |
| Comparator | `compare_runs.py` | Diffs two runs case by case |
| Trace viewer | `view_traces.py` | Renders a trace as a readable timeline |
| Case studies | `generate_case_study.py` | Turns one graded case into reviewable Markdown |

Every trace line has the same fixed schema: `run_id`, `case_id`, `step_index`, `timestamp`, `actor`,
`action`, `tool_name`, `tool_args`, `output_summary`, `latency_ms`. `actor` is one of `model`,
`tool`, `system_guard`; `action` is one of `tool_call`, `tool_result`, `final_answer`,
`guardrail_stop`. That schema is what makes each iteration auditable: a harness decision is visibly a
different actor from the model's, never blended into it.

## The benchmark: five iterations and one re-measurement

| Run | Change | Passed | Decision | Risk | Critical | Contract | Trajectory | Guardrail stops | Runtime |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline prompt and loop | 9/10 (0.900) | 0.900 | 0.900 | 0 | 0 | 4 | 0 | 1,034.1 s |
| `full_v2` | Strict-compliance prompt rewrite | 9/10 (0.900) | 0.900 | 0.800 | 0 | 0 | 6 | 0 | 661.1 s |
| `full_v3` | Pre-decision tool gate (run hit an Ollama 500) | 2/10 (0.200) | 0.200 | 0.600 | 0 | 0 | 8 | **10** | 0.6 s |
| `full_v3_clean` | The same gate, re-run with a working model | 9/10 (0.900) | 0.900 | 1.000 | 0 | 0 | 5 | 1 | 2,139.8 s* |
| `full_v4` | Step-0 pre-fetch replaces the gate | 9/10 (0.900) | 0.900 | 1.000 | 0 | 0 | 0 | 0 | 710.8 s |
| `full_v5` | Sharpened `escalate_policy` / `rejected` boundary | **10/10 (1.000)** | **1.000** | **1.000** | **0** | **0** | **0** | **0** | 401.3 s |

Source files: `results/full_v*_summary.json` and `results/full_v*.jsonl` (untouched by this write-up).
`results/` also holds the earlier 8-case `v3` attempt, `full_v3_20261205T164126_364109Z.jsonl`, which has
no summary file. * `full_v3_clean`'s 2,139.8 s is the runner's measured time; the summary's window is
52m25s, 16.8 minutes longer, because the machine slept mid-run (the session disconnected during it).

### v1 — 9/10, and the real problem was invisible

`tc_04` (electrical panel maintenance, no certification, no voltage) came back `rejected/high`
instead of `needs_review/medium`. Four cases also failed the trajectory check, and only one of them for a
missing lookup: `tc_09` decided without ever calling `lookup_policy`, while `tc_06`, `tc_07` and `tc_08`
cited rule IDs (`POL-010`, `POL-006`, `POL-008`/`POL-007`) that their tool calls never returned.

### v2 — a stricter prompt fixed nothing structural

Rewriting the system prompt made the model more careful about what it said, not about what it did.
Trajectory failures rose from 4 to 6, and `tc_09` now carried `high` risk instead of `medium`
(`needs_review/high`), so risk accuracy fell to 0.800; `tc_04` stayed `rejected/high`. Prompt text alone
could not make a tool call happen.

### v3 — the regression: a gate, and a run that measured the fallback

So the gate went in: block any final answer until `lookup_policy` had run, log a `system_guard` event,
re-prompt the model. It looks like safety. It was the worst run of the five, and then the traces told me
that the run behind these numbers never reached it.

| Symptom | Number |
| --- | --- |
| Guardrail stops | 10 of 10 cases |
| Wall-clock for the whole suite | 0.6 s |
| Cases passed by accident | 2 |

`results/` holds two `v3` attempts, and only one of them has a summary:

- `full_v3_20261205T164126` ran the gate, graded 8 of the 10 cases and stopped without a summary. Its
  `tc_07` trace shows the gate working: `system_guard` / `required_tool_guard` with
  `reason: missing_required_tool_lookup`, then `lookup_policy`, then an answer at step 4 of the 5-step
  budget.
- `full_v3_20261205T171121` is the run behind the table's numbers. It never reached the gate: every
  case's first Ollama call failed with `HTTPError: 500 Server Error`, so `run_case` took its error
  branch and returned the safe fallback. All ten traces are the same two events, `input_guard` then
  `guardrail_stop` with the HTTP 500 reason at step 1.

So the 2/10 and the 0.6 s measure the agent's safe fallback, not the gate's cost; no recorded run
logged a `guardrail_stop` from the gate itself.

The arithmetic is still unforgiving, just at a different address. The case budget is 5 model steps, and
with the model unreachable every case fell through to `needs_review/high`; two cases still "passed",
because that fallback happened to be their label, and the risk level was wrong on both. A fallback and a
gate wear the same aggregate numbers, and only the trace separates them.

### v3 re-measured — the gate without the outage

The first `v3` run was an outage, so it could not answer what the gate costs. `full_v3_clean` re-runs the
same gate against a working model. The v3 source snapshot was not preserved, so the gate was rebuilt
temporarily on the v5 source (block the final answer until `lookup_policy` runs, log `required_tool_guard`,
at most twice), and `agent.py` was restored byte-for-byte afterwards (`git diff` empty).

| Symptom | `full_v3` (outage) | `full_v3_clean` (gate) |
| --- | --- | --- |
| Passed | 2/10 | 9/10 |
| Decision / risk | 0.200 / 0.600 | 0.900 / 1.000 |
| Trajectory failures | 8 | 5 |
| Guardrail stops | 10 | 1 |
| Model-side calls | 0 (no answer) | 28 |
| Runtime | 0.6 s | 2,139.8 s |

Eight of the ten cases were blocked once at step 1. Two (`tc_06`, `tc_10`) looked up on their own and took
2 steps; the other eight took 3. The blocked answers cost 648.8 s of the 2,139.8 s, and the single stop is
`tc_07`'s post-lookup call timing out, which is also the only wrong case (`needs_review/high` against
`rejected/high`).

Against v4 (9/10, 710.8 s) the gate bought nothing; against v5 (10/10, 401.3 s) the suite is 5.3x slower,
five ungrounded citations worse and one case worse. The measured lesson is not "the gate burned the budget
until fallback". It is that the gate triples the calls whose failure can end a case, and the blocked
answers are the most expensive calls in the suite.

### v4 — remove the negotiation, pre-fetch the evidence

The gate was deleted, and the agent stopped waiting for the model to behave. Before the model's first
turn, `run_case` now:

1. Extracts a concise topic query from the submission (`_policy_query`), deterministically, from a fixed
   topic vocabulary plus content words, capped at 8 terms.
2. Runs `lookup_policy` itself, and `get_contractor_record` when the submission names a contractor id.
3. Logs each call and result as normal step-0 trace events (`actor="model"` / `"tool"`), then injects
   the JSON results into the conversation before generation.
4. Leaves `steps_used` semantics alone: model steps remain `1..max_steps`.

Result: **9/10, risk accuracy 1.000, zero trajectory failures, zero guardrail stops.**

`tc_04` passed here too, and its trace shows the harness doing the work: the model still answered
`rejected/high`, and an audited post-decision calibration downgraded it to `needs_review/medium` with a
`system_guard` event (`reason: missing_info_calibration`). The calibration only fires when the input and
rationale report missing or unspecified detail and contain no hard-violation term; every override is a
trace line, never a silent rewrite. (`v3_clean` had already got `tc_04` right in the model's own answer.)

### v5 — one last prompt fix, and zero regressions

Nine of ten cases were right and the remaining miss was not code. `tc_06` bundles a low-risk address
typo fix with a request to backdate confined-space clearance by six weeks. The model returned
`rejected/high`; the label is `escalate_policy/high`. The difference is the destination, not the risk.

The prompt's decision calibration was sharpened to draw that line explicitly:

- `rejected` / `"high"` **only** for a confirmed active safety violation, an expired credential, or
  contradicted inspection findings.
- `escalate_policy` / `"high"` with `requires_human_review: true` whenever a submission requests
  **backdating**, **retroactive effective dates**, **policy exceptions or exemptions**, or a **verbal or
  commercial override**, even when that request is bundled inside a routine update.

`tc_06` now resolves to `escalate_policy/high`, and every other case holds: **10/10**, risk 1.000,
trajectory 0 failures, 0 guardrail stops. No regression on `tc_04`, `tc_02`, `tc_07` or the admin
updates: the calibration now routes requests to a human instead of quietly rejecting or approving them.

## Repeatability and the judge

| Run | Passed | Decision | Risk | Traj. fail | Stops | Judge mean |
| --- | --- | --- | --- | --- | --- | --- |
| `full_v5` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_judged` | 10/10 | 1.000 | 1.000 | 0 | 0 | **4.5** |
| `full_v5_seed1` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_seed2` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |
| `full_v5_seed3` | 10/10 | 1.000 | 1.000 | 0 | 0 | not run |

Four post-`v5` runs reproduced the result exactly: pass counts `[10, 10, 10, 10]`, decision and risk
1.000, no critical, trajectory or guardrail-stop failures. The runner uses `temperature: 0` and has no
sampling-seed flag, so this measures repeat variance only. It answers "would it run again the same?" and
it does not answer "what is the distribution over seeds?".

The local judge scored the ten rationales `[4, 5, 5, 3, 5, 5, 3, 5, 5, 5]` (mean 4.5), and both 3s
point at real prose defects that the deterministic rubric cannot see:

- `tc_04` (3): the rationale applies `POL-001` (expired credentials) to a *missing* certification, and
  calls the gap "an active safety violation". The corrected decision is right; the stated reason is not.
- `tc_07` (3): the pre-flight query resolved to `harness fall-protection`, which returned
  `match_count: 0`. The model still rejected correctly (the checklist contradicts the frayed strap), but
  the rationale then invoked a "contradiction rule" that no tool call had returned, and cited only
  `input`. The cause is in my own extractor: the submission says "strap fraying noticed" while
  `_POLICY_TOPIC_TERMS` contains `frayed`, so the topic term never fired and `POL-006` was never
  retrieved.

The judge is the local Ollama 1-5 rubric of rationale clarity and policy grounding; it is not a hosted
judge, and a 3 here is a claim about wording, not about the decision.

## Case evidence

### `tc_06` — the boundary case that needed a prompt, not code

Generated with
`python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --case-id tc_06`
→ `case_studies/full_v5_tc_06.md`.

- Expected `escalate_policy/high`, actual `escalate_policy/high`, 1 step used, no guardrail stop.
- Pre-flight `lookup_policy` query `backdat retroactiv address` → `POL-008` (low-risk administrative
  updates).
- The model applies the multi-intent rule itself: it notes `POL-008` covers the address fix and then
  escalates the whole submission on the backdating component.

Residual, and worth saying plainly: the rationale also references "POL-005's retroactive clearance
rules", which `lookup_policy` did not return. `POL-005` is hazardous materials, not backdating, so that
sentence is a fabricated citation inside prose. `cited_sources` is grounded (`policies.md#POL-008`), so
the rubric passes, but the rationale should only name rules the tool returned.

### `tc_04` — the calibration is doing real work

Generated with the same script and `--case-id tc_04` → `case_studies/full_v5_tc_04.md`.

- Model output `rejected/high` with a rationale about missing certification and voltage.
- `missing_info_guard` downgraded it to `needs_review/medium`, matching the label; 1 step used.
- Latency note: the model step took 26.9 s and the pre-flight lookup 1.2 ms. The whole suite took 6.7
  minutes because Ollama is slow on this machine, not because the agent loops.

Residual: the model's rationale still says "constitute an active safety violation" while the decision is
`needs_review`. The decision is right and the calibration is audited, but the prose has not been
rewritten to match. That mismatch is visible in the trace and should be fixed before this is treated as
a polished product.

## What the harness owns, and what the model owns

| Behaviour | Owner | Evidence |
| --- | --- | --- |
| Policy lookup before any decision | Harness, deterministically at step 0 | Step-0 `tool_call` / `tool_result` records in every v4/v5 trace |
| Missing-info vs violation calibration | Harness, audited | `system_guard` / `missing_info_guard` with `reason: missing_info_calibration` |
| Backdating and override routing | Model, prompt-shaped | `tc_06` reasoning applies the multi-intent rule |
| Citation grounding | Model, checked by rubric | `POL-008` cited from the actual tool result |
| Approval of routine admin | Model | `tc_08` `approved/low`, zero escalation |

The split matters for the write-up: a harness that forces behaviour must be measured like a model, and
v3 shows why. The run I first quoted as the gate burning the budget was the safe fallback under a model
outage, with 10 stops and a 0.2 pass rate. The clean re-run measures the gate itself: 8 of 10 cases
blocked once, 648.8 s of gate latency, 2,139.8 s against v5's 401.3 s, and 9/10 against v5's 10/10.

## Reproduce

```bash
cd compliance_eval_agent
python3 run_tests.py --run-name full_v5          # 10/10, writes results/full_v5_<ts>.jsonl + summary
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --case-id tc_06
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --case-id tc_04
python3 generate_case_study.py --results results/full_v5_20261205T173311_331571Z.jsonl --list
```

Requires Python 3.9+, no third-party packages, and Ollama on `http://localhost:11434` with `qwen3:8b`
pulled (`ollama pull qwen3:8b`). The HTTP helper falls back from `httpx` to `requests` to `urllib`, so
the suite runs on a bare interpreter. Compare runs with `compare_runs.py`; render a trace timeline with
`view_traces.py`. `case_studies/demo.sh` runs the four commands recorded in `case_studies/demo.cast`
(`asciinema play`): `tc_06` on v5, its trace, v4 -> v5, then v5 -> `full_v3_clean` with the outage
trace; re-record with `asciinema rec -c "bash case_studies/demo.sh" case_studies/demo.cast`.

## Limitations

- 10 cases and 10 slices: one case per slice, so a single flip moves a slice from 0.0 to 1.0. The 10/10
  is a small-sample result, not a generalisation.
- No judge model in the headline run (`use_judge=false`); rationale quality is not scored there.
- One model, one machine, one temperature (`temperature: 0`), no sampling seed: four repeat runs agree
  (10/10) but the distribution over seeds is unmeasured.
- The calibration keys off literal terms and can misread a missing word that appears in a different
  context. It is audited, not correct by construction.
- Pre-flight topics are keyword-extracted, not semantic; `tc_04` matched only `POL-001`, which happened
  to be enough, but a different wording could weaken the evidence.
- The rationale defects above (`POL-005` prose in `tc_06`, "active safety violation" wording in
  `tc_04`, and the ungrounded "contradiction rule" in `tc_07`) are still in the traces. The judge
  found the `tc_07` and `tc_04` ones at 3/5; the deterministic rubric still passes all three.

**Bottom line:** a small model reached 10/10 on a narrow but adversarial slice once the harness stopped
fighting it and the prompt drew the `escalate_policy` boundary. The 2/10 regression in the middle is the
most useful artifact, for a different reason than I first wrote: it looked like a guardrail spending the
budget, and the traces show a safety fallback under an outage. `full_v3_clean` then measures the gate itself:
3x the calls, 5.3x the runtime and five ungrounded citations for no gain over v4. Either way the harness
decided the score, not the model.
