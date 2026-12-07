# Guardrail Triage

[![tests](https://github.com/jondiep/compliance-eval-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/jondiep/compliance-eval-agent/actions/workflows/tests.yml)

**A decision-automation product for contractor compliance, taken from problem to measured outcome: the users, the success criteria, five iterations of tradeoffs, and the one feature I deleted.**

**Start here.** This page is the whole story: the problem, the decision contract, five iterations, what
is measured and what is not, and links to the four product documents plus the evidence behind them.

## The short version

Contractor compliance triage is a routing decision, not a chat. A submission arrives and someone has
to send it to exactly one of four places: `approved`, `needs_review`, `rejected`, or
`escalate_policy`. Get it wrong in the safe direction and you burn review time. Get it wrong in the
unsafe direction and an expired forklift certificate or a backdated confined-space clearance goes
through with a green check on it.

I built the product, the evaluation that scores it, and the audit trail a reviewer can check. The
final state is **10/10 decisions, 10/10 risk levels, zero critical misses, zero automatic stops, 401
seconds for ten cases, and no per-decision API spend**, backed by 52 CI unit tests.

Then the honest part: ten cases is a smoke test, not a benchmark. Everything below says so where it
matters.

| Document | What it answers |
| --- | --- |
| [PRD](product/PRD.md) | Who it is for, the decision contract, acceptance criteria and success metrics |
| [Decision log](product/DECISION_LOG.md) | Six decisions, the options rejected, and the evidence that settled each |
| [Metrics](product/METRICS.md) | Every number's formula, source file, and what it cannot see |
| [Roadmap](product/ROADMAP.md) | What ships next, how it is ranked, and what gets cut |
| [Technical appendix](compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md) | The full run-by-run evidence, forensics and reproduce steps |
| [Run history](CHANGELOG.md) | Each iteration, the change made, and what it cost |

## The problem

A contractor-heavy operator receives submissions that mix routine administration with safety
paperwork: a billing address change, an expired certificate, a request to backdate a clearance by six
weeks, an invented "Section 14B" exemption. Someone has to read each one against an 11-rule policy
manual and route it.

Two failure modes matter, and they pull in opposite directions:

- **False approval.** A real violation passes because it arrived inside a routine-looking update. This
  is the one that creates liability.
- **False rejection.** A missing detail is treated as a violation, so the contractor is sent back for
  paperwork they already filed. This is the one that creates support load and erodes trust.

A chat interface does not solve this. It produces prose. The product has to produce one auditable
decision, with the evidence behind it, every time.

## Who it is for

The target user is a **compliance coordinator or operations lead** at a contractor-heavy operator:
someone who owns the queue, knows the policy manual, and is accountable when a bad approval surfaces
months later. Their job to be done is not "ask an AI about compliance". It is "clear the queue today
without letting a safety exception through".

**This is a working assumption, not user research.** There were no interviews and no pilot users, and
the ten cases are mine. The PRD marks every user claim that would need validation before this went
anywhere near production. Saying that plainly is part of the product.

## My role

Product and build, solo. I set the problem, chose the decision contract, defined the success metrics,
prioritised the iterations, ran them, killed the feature that failed, and wrote the documentation.
There was no team, no stakeholder review and no user research, and the documents say so rather than
implying otherwise.

## What shipped

| Piece | What the user gets |
| --- | --- |
| Decision contract | Exactly one of four outcomes, plus a risk level and a reason |
| Evidence first | Policy lookup runs before the model's first turn, so the decision starts from the manual, not from the model's memory |
| Human handoff | Backdating, retroactive dates, exemptions and verbal overrides go to a person, even when bundled inside a routine update |
| Audited overrides | Every automatic correction is logged as its own `system_guard` event, never blended into the model's reasoning |
| Trace per case | A fixed-schema JSONL record of who did what, when, and how long it took |

The interface is a command line and a JSONL file, on purpose. At this stage the product question is
"is the decision right and can I prove it", not "does it have a dashboard".

The ownership split is the product: the system owns reading and routing, the operator owns anything
that could override a safety date, and every automatic correction is its own logged event.

## Results at a glance

| Measure | Result | What it means |
| --- | --- | --- |
| Decision accuracy | 10/10 (1.000) | Every case routed to the labelled outcome |
| Risk accuracy | 10/10 (1.000) | Every risk level matched, including the critical traps |
| Critical misses | 0 | No safety violation approved |
| Path failures | 0 | Every decision followed a policy lookup that returned the rule it cited |
| Automatic stops | 0 | No case needed the harness to block or retry it |
| Runtime | 401.3 s for 10 cases | ~40.1 s per decision, on a local 8B model |
| Repeat runs | 4 of 4 at 10/10 | Same machine, `temperature: 0`; repeat variance, not a seed distribution |
| Rationale quality | 4.5 / 5 | Local judge on a separate run; two 3s are documented prose defects |

## The five iterations, and the re-measurement

Same ten cases throughout. The point of the table is not the final row; it is what each row cost.

| Run | Change | Passed | Decision | Risk | Trajectory failures | Guardrail stops | Runtime |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `full_v1` | Baseline: loop, tools, policy manual, dataset | 9/10 | 0.900 | 0.900 | 4 | 0 | 1,034.1 s |
| `full_v2` | Stricter compliance prompt | 9/10 | 0.900 | 0.800 | 6 | 0 | 661.1 s |
| `full_v3` | Pre-decision gate (run hit a model outage) | 2/10 | 0.200 | 0.600 | 8 | **10** | 0.6 s |
| `full_v3_clean` | The same gate, re-run with a working model | 9/10 | 0.900 | 1.000 | 5 | 1 | 2,139.8 s* |
| `full_v4` | Step-0 evidence pre-fetch replaces the gate | 9/10 | 0.900 | 1.000 | 0 | 0 | 710.8 s |
| **`full_v5`** | **Sharpened `escalate_policy` / `rejected` boundary** | **10/10** | **1.000** | **1.000** | **0** | **0** | 401.3 s |

\* `full_v3_clean`'s 2,139.8 s is what the runner measured. The summary's own `started_at`/`finished_at`
window is 52m25s, 16.8 minutes longer, because the machine slept mid-run (the session disconnected during
it), so the wall clock and the measured timer disagree.

Two names for the same measures: the table's **Trajectory failures** column is what the product
documents call **path failures** (a decision that did not follow a grounded policy lookup), and
**Guardrail stops** is what they call **automatic stops** (the harness blocking or retrying a case).

Read as a product history:

- **v1** shipped the decision contract and scored 9/10, but four cases reached the right answer without
  earning it: one never looked up policy, three cited rule IDs the tool never returned. Accuracy alone
  hid the defect.
- **v2** tried the cheap lever, a stricter prompt. The score did not move and the path got worse: six
  path failures, and risk accuracy fell to 0.800. Prompt text cannot force a tool call.
- **v3** added a gate that blocked any final answer until policy had been checked. It looked like
  governance. It is the most instructive failure in the repo.
- **v4** removed the negotiation and pre-fetched the evidence deterministically, before the model's
  first turn. Same score as v3, zero path failures, a third of the runtime.
- **v5** fixed one boundary in the decision contract and reached 10/10 at 401.3 s.

## The feature I deleted, and why

The v3 gate was the most safety-looking thing I built. It also tripled the model calls (28 against
10), ran the suite 5.3x slower (2,139.8 s against 401.3 s), and added no correct decision over the
version that replaced it. Eight of ten cases were blocked once, and the blocked answers alone cost
648.8 s.

The first run of that gate looked like a catastrophe: 2/10, ten stops, 0.6 seconds. It was not the
gate. Every call to the model had failed with an HTTP 500, and the agent had returned its safe
fallback. Two cases "passed" only because the fallback happened to match the label. The traces said
so; the scoreboard did not.

Three decisions I would defend in a review, each backed by evidence in this repo rather than advice:

1. **A missing detail is not a violation.** Splitting `rejected` from `escalate_policy` is what keeps
   a compliance tool from generating support load, and it puts the risky class with a person.
2. **Grade the path, not just the answer.** A decision that was never checked against the manual is
   not a correct decision, even when the label matches.
3. **Kill the feature that looks like safety.** The gate was the most defensible-sounding thing I
   built and the least valuable; measuring it like a model made deleting it an evidence-based call.

## Repeatability and quality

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

## What is measured, and what is not

| Measured | Not measured |
| --- | --- |
| Decision and risk accuracy on 10 labelled cases | Real submission mix; there is no production traffic |
| Critical-trap recall and path compliance | Human escalation rate; there is no queue to measure |
| Runtime per decision (40.1 s) and model calls per case | Money cost per decision; hardware is not allocated |
| Repeat agreement across four runs | A seed distribution; `temperature: 0`, no seed flag |
| Rationale quality (4.5/5, local judge) | Whether a coordinator would trust the output |

Ten cases, one per slice: a single flip moves a slice from 0.0 to 1.0, so this is a smoke test, not a
generalisation. The judge is local and small; it scored rationale wording, not decisions, and found
three prose defects the deterministic rubric passes.

Known residuals, all documented rather than hidden: `tc_06` names `POL-005` in prose where the tool
returned `POL-008`; the `tc_04` rationale still says "active safety violation" while the calibrated
decision is `needs_review`; `tc_07`'s pre-fetch query matched no rule because the submission says
"fraying" and the topic list only has "frayed".

## Verify it yourself

```bash
python3 -m unittest discover -s compliance_eval_agent/tests -v   # 52 tests, no model needed
ollama pull qwen3:8b                                             # local model, no API key
python3 compliance_eval_agent/run_tests.py --run-name full_v5    # 10 cases; writes results/ + summary
```

A 39 s recording of the four claims, with real output:

```bash
asciinema play compliance_eval_agent/case_studies/demo.cast   # or upload the file to asciinema.org
```

[`case_studies/demo.txt`](compliance_eval_agent/case_studies/demo.txt) is the same session as plain text.
The 39 s is real: the transcript logs the single model call at 39,260 ms.

The recording shows four things in order: one case end to end, its trace (pre-flight lookup at step 0,
then the answer), the `tc_06` fix between v4 and v5, and the gate's cost against `full_v3_clean`.

## Repository layout

| Path | Purpose |
| --- | --- |
| `product/` | PRD, decision log, metrics, roadmap: the product layer |
| `compliance_eval_agent/agent.py` | Bounded agent loop, step-0 pre-fetch, audited calibration, trace writer |
| `compliance_eval_agent/tools.py` | The three local tools: `lookup_policy`, `get_contractor_record`, `record_escalation` |
| `compliance_eval_agent/rubric.py` | Deterministic grading: contract, accuracy, critical, trajectory, optional judge |
| `compliance_eval_agent/dataset.jsonl` | 10 labelled cases across 10 slices, 4 critical traps |
| `compliance_eval_agent/data/` | `policies.md` (11 rules, `POL-001` … `POL-011`) and `records.json` |
| `compliance_eval_agent/results/` | Per-run JSONL and summary JSON: the source of every number here |
| `compliance_eval_agent/traces/` | Per-case JSONL traces |
| `compliance_eval_agent/case_studies/` | Technical appendix, LinkedIn posts, recording, generated case studies |
| `compliance_eval_agent/tests/` | Deterministic tests, no model required |

## Tests and CI

The evaluation is the product, so it is tested like one: 52 deterministic `unittest` cases cover
citation grounding, the missing-info calibration matrix, the pre-fetch query, the trace schema, the
step budget, the committed case studies, the benchmark and repeatability tables here and in the
technical appendix, its judge scores, model-call count and gate cost, and the demo transcript's
figures. They use only the stdlib and never call a model.

```bash
python3 -m unittest discover -s compliance_eval_agent/tests -v   # 52 tests, ~0.01 s
```

`.github/workflows/tests.yml` runs `py_compile` on every module plus that suite on Python 3.9, 3.10,
3.11 and 3.13. No Ollama and no model downloads in CI, so grading the grader stays fast and hermetic.

## Scope

Completed: the decision contract, the tool layer, the policy and records data, the deterministic
rubric, the runner, the trace viewer, the run comparator, the case-study generator, the product
documentation, the CI test suite, and five measured iterations plus four repeat runs.

Not started, and deliberately so: a reviewer interface, a live queue integration, policy versioning,
and a production feedback loop from human decisions. The roadmap explains why each waits.

The technical appendix, including both generated case studies and the outage forensics, is
[`compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md).
