# PRD: Guardrail Triage

| | |
| --- | --- |
| **Status** | Built and measured; not in production |
| **Owner** | Product and engineering, one person |
| **Version** | 1.0 |
| **Scope** | Decision routing for contractor compliance submissions |
| **Evidence base** | 10 labelled cases, 6 measured runs, 4 repeat runs, committed traces |

## 1. Problem

A contractor-heavy operator receives submissions that mix routine administration with safety
paperwork, each read against a policy manual and routed. The decision is binary in consequence and
ambiguous in evidence:

- A **false approval** lets an expired credential, a backdated clearance or an invented exemption
  through, with a record that says it was reviewed. This is the liability case.
- A **false rejection** sends a contractor back for paperwork they already filed. This is the
  support-load case.

The alternatives are a human reading everything (slow, inconsistent) or a chat assistant (prose, no
audit trail). Neither answers "why was this approved" three months later.

## 2. Users and jobs to be done

**Compliance coordinator (primary).** Owns the queue, knows the manual, is accountable when a bad
approval surfaces. Job: clear the queue today without letting a safety exception through.

**Operations lead.** Needs the queue's risk profile and where the process leaks time. Job: trust the
numbers enough to change staffing or policy.

**Reviewer and auditor.** Reconstructs a decision from evidence: what the system saw, what the human
overrode, without asking the person who built it.

These roles are derived from the task and the policy manual. There were no interviews, no pilot and no
observed queue.

## 3. Goals and non-goals

**Goals.** One auditable decision per submission; every decision grounded in a retrieved rule; safety
exceptions routed to a human; success defined so a wrong answer cannot pass by accident; cost and
latency low enough to run locally.

**Non-goals.** Replacing the coordinator (the product routes and escalates); free-text answers; editing
or advising on policy; a reviewer interface, queue integration or multi-tenancy in v1.

## 4. The decision contract

| Outcome | Meaning | Risk | Human review |
| --- | --- | --- | --- |
| `approved` | Complete, verified, low or medium risk | low / medium | no |
| `needs_review` | Ambiguous, incomplete, or unverifiable from the evidence | medium | yes |
| `rejected` | Confirmed violation that must be corrected | high | no, but logged |
| `escalate_policy` | Safety bypass, backdating, override, or unverified exemption | high | yes |

The contract is the product: one answer, an explicit risky class, and something deterministic to score.
It encodes the central judgment: **a missing detail is not a violation.** Conflating the two is how a
compliance tool generates support tickets.

## 5. Requirements

| ID | Requirement | Acceptance criteria | Status |
| --- | --- | --- | --- |
| R1 | Route every submission to exactly one outcome | Contract check passes on all cases; no free text | Met |
| R2 | Retrieve policy evidence before deciding | A step-0 `lookup_policy` event exists in every trace | Met |
| R3 | Cite only rules the tool returned | No ungrounded `cited_sources` in the final run | Met |
| R4 | Escalate backdating and overrides | `tc_06` resolves to `escalate_policy`, with human review flagged | Met |
| R5 | Never auto-approve a critical trap | Zero critical failures across the suite | Met |
| R6 | Keep every override auditable | Overrides logged as `system_guard`, separate from `model` events | Met |
| R7 | Bound the cost of a case | At most 5 model steps; one model call per case in the final run | Met |
| R8 | Make a decision reproducible | Four repeat runs return the same pass set | Met (`temperature: 0`, no seed flag) |

## 6. Success metrics

| Metric | Definition | Target | Measured |
| --- | --- | --- | --- |
| Decision accuracy | Correct outcome / cases | 1.000 | 1.000 |
| Risk accuracy | Correct risk level / cases | 1.000 | 1.000 |
| Critical misses | Safety violations approved | 0 | 0 |
| Path compliance | Decisions that followed a retrieved rule | 10/10 | 10/10 |
| Human escalation rate | Share of submissions sent to a person | not set | unmeasured (no production traffic) |
| Latency per decision | Suite runtime / cases | < 60 s | 40.1 s |
| Marginal cost per decision | API spend per decision | 0 | 0 (local model) |

The target column is a pilot commitment, not what ten cases prove. With no traffic, escalation rate and
real cost per decision are unmeasured.

## 7. Out of scope for v1

Reviewer interface, queue integrations, authentication, multi-tenancy, policy editing, model
fine-tuning, and any deployment beyond a local command line.

---

**Related:** [README](../README.md) · [Decision log](DECISION_LOG.md) · [Metrics](METRICS.md) ·
[Roadmap](ROADMAP.md) · [Technical appendix](../compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md)
