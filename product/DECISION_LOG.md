# Decision log

Six product decisions that shaped Guardrail Triage. Each entry records what the options were, why the
choice was made, what it cost, and what would reopen it. Engineering detail for each run is in
[`../CHANGELOG.md`](../CHANGELOG.md); the measured numbers are in
[`../compliance_eval_agent/results/`](../compliance_eval_agent/results/).

---

## D1: Ship a four-outcome contract, not a chat answer

**Context.** A submission needs one disposition. A model can produce a paragraph explaining its
reasoning, which reads well and decides nothing.

**Options.**

1. Free-text rationale with an implied recommendation.
2. A binary approve/reject decision.
3. Four outcomes plus a risk level and a review flag.

**Decision.** Option 3: `approved`, `needs_review`, `rejected`, `escalate_policy`, each with low,
medium or high risk and a `requires_human_review` flag.

**Why.** Binary forces every ambiguous case into the wrong bucket. The four-outcome contract separates
"this is wrong" from "a person needs to own this", which is the distinction that protects the operator.
It also makes the evaluation deterministic: a label can be compared exactly, and a rationale cannot.

**Cost.** More label work per case, and a taxonomy the user has to learn. A reviewer who disagrees with
the four buckets cannot express it without a fifth.

**Revisit if.** Real submissions cluster in one bucket, or the escalation class grows past roughly a
third of the queue and stops being an exception path.

---

## D2: Grade the path, not just the answer

**Context.** The first version scored 9/10 and looked finished. Four of those nine had decided without
retrieving evidence, and one never called the policy tool at all.

**Options.**

1. Score the outcome only.
2. Score the outcome plus a rationale-quality judge.
3. Score the outcome, the risk, the critical traps, and the decision path.

**Decision.** Option 3. Every case is checked for outcome, risk, critical-trap recall, and whether the
decision followed a policy lookup that actually returned the rules it cited.

**Why.** The path check is what caught the real defect. A label that matches for the wrong reason is
not a correct decision, and it is exactly the failure a compliance reviewer would miss in a dashboard.
It also survived the outage: two cases "passed" under a fallback, and only the trace showed it.

**Cost.** Four checks are harder to explain than one, and the path check can fail a case whose
decision is right. That happened: `v3_clean` scored 9/10 with five path failures.

**Revisit if.** The path check starts failing correct decisions for stylistic reasons, or the model
stops being the component that retrieves evidence.

---

## D3: Delete the guardrail gate and pre-fetch evidence instead

**Context.** v2 showed a stricter prompt could not force a tool call. The obvious next move was code
that blocks the answer until the model behaves.

**Options.**

1. Keep the gate and re-prompt until the tool runs (at most twice per case).
2. Pre-fetch the evidence deterministically before the model's first turn.
3. Accept the path failures and rely on the prompt.

**Decision.** Option 2, after measuring option 1 properly.

**Evidence.** The gate did work: it blocked 8 of 10 cases once, at step 1. It also tripled the model
calls (28 against 10), ran the suite 5.3x slower (2,139.8 s against 401.3 s), and added no correct
decision over the version that replaced it. The blocked answers alone cost 648.8 s. The pre-fetch
reached the same 9/10 with zero path failures at 710.8 s, and the final prompt reached 10/10 at 401.3 s.

**Cost.** The pre-fetch is deterministic and therefore brittle in a different way: a keyword query can
miss a rule. `tc_07` did exactly that, because the submission says "fraying" and the topic list has
"frayed".

**Revisit if.** Retrieval quality falls below the path check, or the policy manual grows past what a
keyword query can cover. At that point the answer is better retrieval, not a gate.

---

## D4: Escalate the risky class to a human, do not auto-reject it

**Context.** `tc_06` bundled a low-risk address fix with a request to backdate a safety clearance by six
weeks. The model rejected it. The right answer was escalation.

**Options.**

1. Reject anything containing a violation term.
2. Approve the routine part and reject the rest.
3. Escalate the whole submission to a person when it requests backdating, retroactive dates, an
   exemption, or a verbal or commercial override.

**Decision.** Option 3, even when the request is buried inside a routine update.

**Why.** Rejection is a decision the system is allowed to make; overriding a safety date is not. The
difference is who owns the outcome, not how bad it is. Routing it to a human keeps the liability with
the operator and keeps the model inside its competence.

**Cost.** More human work. The escalation rate is the metric that would tell us whether this is
sustainable, and it is unmeasured because there is no production traffic.

**Revisit if.** The escalation queue becomes the bottleneck, or reviewers consistently overturn
escalations in one direction.

---

## D5: Run a local 8B model instead of a hosted API

**Context.** The product needs a model that reads a submission and applies a decision contract.

**Options.**

1. A hosted frontier model.
2. A local 8B model (`qwen3:8b` through Ollama).
3. Rules only, no model.

**Decision.** Option 2 for this version.

**Why.** No per-decision API spend, no data leaving the operator's machine, and no key management: all
three matter for compliance work. A narrow, well-specified routing task is also the case where a small
model has the best chance, which makes it a fair test of the harness rather than of model scale.

**Cost.** Latency: 401.3 s for ten cases, about 40.1 s per decision, on this machine. The quality ceiling
is real; the judge found prose defects a frontier model would probably not produce.

**Revisit if.** Decision accuracy plateaus below target after the harness is exhausted, latency blocks a
same-day queue, or the operator's data policy allows a hosted model.

---

## D6: Freeze the ten cases across iterations

**Context.** Every iteration could have added cases. That would have made each version look better and
each comparison meaningless.

**Options.**

1. Grow the dataset every iteration for coverage.
2. Freeze the suite and compare versions on the same ten cases.
3. Freeze, then expand once at the end.

**Decision.** Option 2 for the iteration series, with expansion as the first roadmap item.

**Why.** The five-version comparison is only honest if the test set does not move. It is also what makes
the regression visible: v3's 2/10 is comparable to v1's 9/10 because both ran the same ten cases.

**Cost.** Coverage. Ten cases, one per slice, means a single flip moves a slice from 0.0 to 1.0, and the
result does not generalise. Every document says so.

**Revisit if.** A change cannot be evaluated on the frozen set, or the residuals start repeating across
slices. Expanding to 50+ cases is the next evidence step either way.

---

**Related:** [README](../README.md) · [PRD](PRD.md) · [Metrics](METRICS.md) ·
[Roadmap](ROADMAP.md) · [Technical appendix](../compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md)
