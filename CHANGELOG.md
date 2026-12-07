# Run history

Evidence log for the five measured iterations of the same 10-case suite, plus one clean re-run of
`full_v3` after its first attempt was lost to an Ollama HTTP 500. Each run's `results/` and `traces/`
evidence is committed. The product-level choices those runs settled are in
[`product/DECISION_LOG.md`](product/DECISION_LOG.md); the product narrative is in
[`README.md`](README.md).

Per-iteration source snapshots were **not** preserved, so the source in this repository is the final
(`full_v5`) state; the prompt and harness changes are described here as they were made.

Correction: the `full_v3` account below was rewritten after re-reading its traces. The recorded run
never reached the gate; every Ollama call failed with `HTTPError: 500` and the agent fell back.

| Run | Change | Passed | Decision | Risk | Traj. fail | Stops | Runtime |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline agent, tools, manual, dataset | 9/10 | 0.900 | 0.900 | 4 | 0 | 1,034.1 s |
| `full_v2` | Strict-compliance system prompt | 9/10 | 0.900 | 0.800 | 6 | 0 | 661.1 s |
| `full_v3` | Pre-decision tool gate (regression) | 2/10 | 0.200 | 0.600 | 8 | 10 | 0.6 s |
| `full_v3_clean` | The same gate, re-run with a working model | 9/10 | 0.900 | 1.000 | 5 | 1 | 2,139.8 s* |
| `full_v4` | Step-0 pre-fetch replaces the gate | 9/10 | 0.900 | 1.000 | 0 | 0 | 710.8 s |
| `full_v5` | Sharpened `escalate_policy` / `rejected` boundary | **10/10** | **1.000** | **1.000** | **0** | **0** | 401.3 s |

\* `full_v3_clean`'s 2,139.8 s is the runner's measured time; the summary's `started_at`/`finished_at`
window is 52m25s, 16.8 minutes longer, because the machine slept mid-run (the session disconnected during
it).

## `full_v1` — baseline

- Bounded single-case loop (`max_steps = 5`), three local tools, an 11-rule
  policy manual (`POL-001` … `POL-011`), contractor records, a 10-case dataset.
- Traces: fixed 10-key JSONL schema with `actor` in `model` / `tool` /
  `system_guard`.
- Result: 9/10. `tc_04` produced `rejected/high` instead of
  `needs_review/medium`; four cases failed the trajectory check: `tc_09` never
  called `lookup_policy`, and `tc_06`, `tc_07`, `tc_08` cited rule IDs their
  tool calls never returned.

## `full_v2` — a stricter system prompt

- Replaced `SYSTEM_PROMPT` with a strict-compliance version: mandatory
  `lookup_policy` before any decision, zero trust for verbal or commercial
  overrides, contradictions must be rejected, missing proof must be reviewed.
- Result: 9/10. Trajectory failures rose 4 → 6 and risk accuracy fell to 0.800
  (`tc_09` became `needs_review/high`; `tc_04` stayed `rejected/high`). Prompt text alone could not force a
  tool call.

## `full_v3` — the regression

- Added a code-level gate: block any final answer until `lookup_policy` had run,
  log a `system_guard` / `required_tool_guard` event, re-prompt the model, and
  allow at most two blocks per case.
- Added a `DECISION CALIBRATION` section to the prompt (`needs_review`/medium vs.
  `rejected`/high).
- Result: **2/10, 10 guardrail stops, 0.6 s**. The recorded run
  (`full_v3_20261205T171121`) never reached the gate: every case's first Ollama
  call failed with `HTTPError: 500`, so the error branch returned the safe
  fallback `needs_review/high`. Two cases "passed" only because that fallback
  matched their decision label.
- The gate itself is visible in the earlier 8-case attempt
  (`full_v3_20261205T164126`, no summary): `tc_07` logs a `system_guard` /
  `required_tool_guard` event (`missing_required_tool_lookup`), then
  `lookup_policy`, then an answer at step 4 of 5. No recorded run logged a
  `guardrail_stop` from the gate itself.

## `full_v3_clean` — the gate, measured without the outage

- Cause of the re-run: `full_v3`'s stops were an Ollama failure, so its 2/10
  measures the fallback, not the gate. The v3 source snapshot was not preserved,
  so the gate (block until `lookup_policy` ran, at most twice, logging
  `required_tool_guard`) was rebuilt temporarily on the v5 source. `agent.py` was
  restored byte-for-byte after the run: `git diff compliance_eval_agent/agent.py`
  is empty.
- Command: `run_tests.py --run-name full_v3_clean --model qwen3:8b --max-steps 5`.
- Result: **9/10, decision 0.900, risk 1.000, critical 0, contract 0, trajectory
  5, guardrail stops 1, 2,139.8 s**. The gate fired once at step 1 in 8 of 10
  cases; `tc_06` and `tc_10` looked up on their own at step 1 (2 steps), the other
  eight took 3 steps, and no case reached the 5-step budget.
- Cost: 28 model-side calls against v5's 10 and 2,139.8 s against 401.3 s (5.3x).
  The blocked answers alone account for 648.8 s of gate latency. Five cases cite a
  rule ID their lookup did not return (`tc_01` POL-003, `tc_04` POL-004, `tc_05`
  POL-009, `tc_06` POL-010, `tc_09` POL-002).
- The single stop is `tc_07`: its post-lookup call timed out (`timeout: timed
  out`), so the safe fallback returned `needs_review/high` against the label
  `rejected/high`, and that is the only failed case.
- Read plainly: the gate bought no correct decision over v4 (9/10) and scored
  worse than v5 (10/10 at one call per case), while making the suite slower and
  more fragile.

## `full_v4` — deterministic step-0 pre-fetch

- Deleted the gate, `_missing_required_tools`, `_required_tool_message`,
  `called_tools` and the two-block counter.
- Added `_policy_query` (fixed topic vocabulary plus content words, ≤ 8 terms),
  `_contractor_id`, `_prefetch_summary`, `_prefetch_message`.
- `run_case` now runs `lookup_policy` (and `get_contractor_record` when a
  contractor id appears) **before the model's first turn**, logs the call and
  result as step-0 events (`actor="model"` / `"tool"`), and injects the JSON into
  the conversation. Model steps still occupy `1..max_steps`.
- Added `_calibrate_missing_info`: a `rejected` answer whose input and rationale
  report only missing or unspecified detail, with no hard-violation term, is
  downgraded to `needs_review`/`medium`/review required, and the override is
  logged as `system_guard` / `missing_info_guard` with
  `reason: missing_info_calibration`.
- Removed all `expected_category` / `expected_risk_level` reads from `agent.py`.
- Result: 9/10, risk 1.000, zero trajectory failures, zero guardrail stops.
  `tc_06` still missed (`rejected/high` vs. `escalate_policy/high`).

## `full_v5` — the decision boundary

- Sharpened the prompt's calibration section: `rejected` only for a confirmed
  active safety violation, an expired credential, or contradicted inspection
  findings; `escalate_policy` for backdating, retroactive effective dates,
  policy exceptions or exemptions, or verbal or commercial overrides, even when
  bundled inside a routine administrative update.
- Result: **10/10**, decision 1.000, risk 1.000, zero critical failures, zero
  trajectory failures, zero guardrail stops, 401.3 s.

## Post-`full_v5` measurement

- `full_v5_judged` — the same 10/10 with the local 1-5 judge enabled: mean **4.5**, scores
  `[4, 5, 5, 3, 5, 5, 3, 5, 5, 5]`.
- `full_v5_seed1` … `full_v5_seed3` — three repeat runs, each **10/10**, decision and risk 1.000, no
  critical, trajectory or guardrail-stop failures (pass-count range 10-10). The runner uses
  `temperature: 0` and exposes no sampling seed, so these measure repeat variance, not a distribution
  over seeds.
- New residual the judge exposed: `tc_07`'s pre-fetch query `harness fall-protection` matched zero rules
  because the submission says "strap fraying noticed" while `_POLICY_TOPIC_TERMS` only contains `frayed`.
  The decision stayed correct (`rejected/high`) and the judgement cited only `input`, but the rationale
  named a "contradiction rule" no tool returned, so the judge scored it 3/5. Not fixed here: changing
  the topic list changes `agent.py` behaviour and needs its own measured run.

## Known residuals at `full_v5`

- `tc_06`'s rationale names `POL-005`, which `lookup_policy` did not return;
  `cited_sources` is grounded (`policies.md#POL-008`), so the rubric passes.
- `tc_04`'s rationale still says "active safety violation" while the calibrated
  decision is `needs_review`.
