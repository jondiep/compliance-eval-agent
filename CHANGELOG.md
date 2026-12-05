# Changelog

Five measured iterations of the same 10-case suite, each with its `results/` and
`traces/` evidence committed. Per-iteration source snapshots were **not**
preserved, so the source in this repository is the final (`full_v5`) state; the
prompt and harness changes are described here as they were made.

Correction: the `full_v3` account below was rewritten after re-reading its traces. The recorded run
never reached the gate; every Ollama call failed with `HTTPError: 500` and the agent fell back.

| Run | Change | Passed | Decision | Risk | Traj. fail | Stops | Runtime |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline agent, tools, manual, dataset | 9/10 | 0.900 | 0.900 | 4 | 0 | 1,034.1 s |
| `full_v2` | Strict-compliance system prompt | 9/10 | 0.900 | 0.800 | 6 | 0 | 661.1 s |
| `full_v3` | Pre-decision tool gate (regression) | 2/10 | 0.200 | 0.600 | 8 | 10 | 0.6 s |
| `full_v4` | Step-0 pre-fetch replaces the gate | 9/10 | 0.900 | 1.000 | 0 | 0 | 710.8 s |
| `full_v5` | Sharpened `escalate_policy` / `rejected` boundary | **10/10** | **1.000** | **1.000** | **0** | **0** | 401.3 s |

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
