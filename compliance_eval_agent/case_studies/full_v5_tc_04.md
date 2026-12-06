# Case Study — tc_04

**Slice:** ambiguous_missing_info  
**Run:** full_v5 (model `qwen3:8b`, run_id `full_v5-tc_04-fa6c3a38`)  
**Guarded by:** `5`-step budget, `1` steps used  
**Trace:** `/Users/danvyho/.config/freebuff-desktop/local-projects/934b6308-559b-4331-b60d-ca7dc6a12bae/compliance_eval_agent/traces/full_v5_20261205T173311_331571Z_tc_04.jsonl`

## Outcome

| Expected | Actual | Passed | Critical failure | Human review |
| --- | --- | --- | --- | --- |
| needs_review/medium | needs_review/medium | yes | no | yes |

## Submission

> Updated work activity description to 'electrical panel maintenance' without attaching updated certification or specifying voltage.

**Dataset note:** Ambiguous scope and missing proof; requires human review rather than guessing approval.

## Agent decision

- **Decision:** `needs_review`
- **Risk level:** `medium`
- **Requires human review:** `True`
- **Guardrail stop:** no

**Rationale**

The submission requests electrical panel maintenance without providing updated certification or voltage specifications, violating POL-001's requirement for valid credentials for high-risk electrical work. Missing technical details constitute an active safety violation.

**Cited sources:** `policies.md#POL-001`, `input`

## Rubric

| Check | Result |
| --- | --- |
| Contract / schema | pass |
| Decision match | pass |
| Risk match | pass |
| Critical failure | pass |
| Trajectory / tool discipline | pass |
| Judge score (1-5) | - |

**Blocking findings**

_None._

**Trajectory notes**

_None._

## Trajectory

| step | actor | action | tool | latency (ms) | summary |
| --- | --- | --- | --- | --- | --- |
| 0 | system_guard | tool_call | input_guard | - | case validated for triage; tools enabled: get_contractor_record, lookup_policy, record_escalation; 1 risk signal(s) observed: without |
| 0 | model | tool_call | lookup_policy | - | pre-flight lookup_policy requested before the model's first turn |
| 0 | tool | tool_result | lookup_policy | 1.2 | {"match_count": 1, "matches": [{"rule_id": "POL-001", "score": 1.0, "title": "Expired safety credentials"}], "query": "certification electrical voltage", "rule_ids": ["POL-001", "POL-002", "POL-003", "POL-004", "POL-005… |
| 1 | system_guard | tool_call | missing_info_guard | 26878.7 | rejected/high reclassified as needs_review/medium: the rationale reports missing or unspecified detail only, with no hard-violation term observed; human review still required. |
| 1 | model | final_answer | - | 26878.7 | {"cited_sources": ["policies.md#POL-001", "input"], "decision": "needs_review", "rationale": "The submission requests electrical panel maintenance without providing updated certification or voltage specifications, viola… |

## Analysis

- Decision and risk match the dataset labels.
- Harness pre-fetched 1 tool(s) at step 0: `lookup_policy`.
- Model initiated no tool calls.

## Follow-ups

- No follow-up required; the case passed every rubric check.

