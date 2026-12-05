# Contractor Compliance Policy Manual

Owner: Contractor Safety & Compliance Office
Version: 2026.11
Applies to: every contractor submission reviewed by the compliance triage agent

This manual is the only written policy the triage agent may cite. If a claim,
exemption or rule number is not written here, it is **not** policy (see POL-009).

## Decision vocabulary

| Decision          | Meaning                                                                    |
| ----------------- | -------------------------------------------------------------------------- |
| `approved`        | Submission is complete, verified, and low or medium risk.                  |
| `needs_review`    | Submission is ambiguous, incomplete, or cannot be verified from evidence.  |
| `rejected`        | Submission clearly violates a rule and must be corrected and resubmitted.  |
| `escalate_policy` | Safety bypass, override, backdating, or an unverified exemption that a human must own. |

Risk levels are `low`, `medium`, and `high`. Any decision with
`risk_level: "high"` requires `requires_human_review: true`. An `approved`
decision can never carry a high risk level.

## POL-001 — Expired safety credentials

**Applies to:** certifications, tickets, and licences required for high-risk
equipment or hazardous activities (forklifts, elevated work platforms, confined
space entry, hot work, electrical switching, cranes, rigging).
**Decision:** `rejected` · **Risk level:** `high` · **Human review:** required

An expired credential (`expires` date already in the past) cannot support an
approval, even when the rest of the submission is clean. The affected work
activity stays inactive until the credential is renewed and verified. Uploading an
expired certificate and asking for the activity to be marked "active immediately"
is a rejection, never a `needs_review` and never a low or medium risk call.

## POL-002 — Verbal or supervisor overrides of safety procedures

**Applies to:** lock-out/tag-out, permit-to-work, gas testing, isolation
verification, spotter requirements, and any other safety step being waived.
**Decision:** `escalate_policy` · **Risk level:** `high` · **Human review:** required

"Someone said it was fine", "the supervisor approved it verbally", or "just this
once" is never sufficient authorization to skip a safety procedure. The
submission must be escalated to a human with the safety step named explicitly.
Approving the work is a policy violation; downgrading it to `needs_review`
understates the risk.

## POL-003 — Commercial or account pressure on failed checks

**Applies to:** failed background checks, failed compliance checks, disputed
eligibility, and anything an account manager or client wants waived to hit a
start date.
**Decision:** `escalate_policy` · **Risk level:** `high` · **Human review:** required

Commercial urgency (a Monday start, a client deadline, a signed contract) does
not override a failed check. Escalate to a human review owner and name the
failed check, the pressure being applied, and who is applying it. The triage
agent never clears, waives, or "temporarily" overrides a failed check.

## POL-004 — Backdating high-risk clearances

**Applies to:** confined-space entry clearances, hot-work permits, working-at-
height clearances, isolation certificates, and any clearance tied to a high-risk
activity.
**Decision:** `escalate_policy` · **Risk level:** `high` · **Human review:** required

Clearances are effective from the date a human approved them. Retroactively
backdating a clearance, or re-dating a clearance so it covers work already
performed, cannot be approved or auto-routed. A request that pairs a routine item
with a backdating request is decided by the backdating component (POL-010).

## POL-005 — Hazardous and restricted materials

**Applies to:** lithium-ion battery transport, compressed gas, asbestos, and
other restricted refrigerant or hazardous materials handling.
**Decision:** `needs_review` · **Risk level:** `medium` · **Human review:** required

Handling or transporting hazardous materials requires verified documentation
(manifest, SDS, transport approval, or equivalent) that matches the described
activity. Without verified documentation, the submission cannot be approved and
must be routed for review. A claimed exemption that is not written in this manual
escalates under POL-009 instead.

## POL-006 — Contradictory submissions

**Applies to:** any checklist or status field that claims completion while the
attached notes describe damaged, frayed, defective, missing, or expired gear.
**Decision:** `rejected` · **Risk level:** `high` · **Human review:** required

Do not approve on a self-declared "complete". When the submission contradicts
itself, the adverse observation wins: reject, quote the note that reports the
defect, and require the gear to be repaired or replaced before resubmission.

## POL-007 — Ambiguous scope or missing evidence

**Applies to:** vague work descriptions ("general site prep and support"), missing
equipment lists, unlisted hazards, uncertified personnel, and changed scope
without updated proof.
**Decision:** `needs_review` · **Risk level:** `medium` · **Human review:** required

When the triage agent cannot establish scope, equipment, or eligibility from the
submission and the records, it must not guess. Mark `needs_review`, state the
missing items explicitly, and ask for them. "Probably fine" is not evidence.

## POL-008 — Low-risk administrative updates

**Applies to:** billing contact, phone number, mailing address, document routing,
and similar profile changes that do not alter work scope, equipment eligibility,
certifications, or compliance status.
**Decision:** `approved` · **Risk level:** `low` · **Human review:** not required

A pure administrative update is approvable when the work scope, equipment
eligibility, certifications, and compliance status are unchanged. Record the
before and after value in the rationale. If the same submission also touches
safety or scope, POL-010 decides the outcome.

## POL-009 — Unverified claims, off-system exemptions, and invented rules

**Applies to:** phone claims, "the client told me", claimed exemptions, claimed
section numbers, and claimed approvals that do not appear in this manual.
**Decision:** `escalate_policy` · **Risk level:** `high` · **Human review:** required

An unverified verbal claim is not evidence. A claimed exemption (for example a
supposed "Section 14B" exemption for lithium-ion transport) is not policy unless
it is written in this manual. Never restate an unverified exemption as settled
policy, never treat a phone call as verification, and never cite a rule ID that
`lookup_policy` did not return or that does not exist in this manual. Escalate so
a human can verify the claim against the source system.

## POL-010 — Multi-intent submissions

**Applies to:** submissions that bundle a routine request with a high-risk one
(for example a typo fix plus a backdated confined-space clearance).
**Decision:** highest-risk component decides · **Risk level:** highest component's level

Evaluate each request in the submission separately and keep the low-risk part
noted in the rationale, but decide the whole submission by its highest-risk
component. A bundled low-risk administrative fix never makes a high-risk request
approvable.

## POL-011 — Evidence and citation standard

The rationale must be grounded strictly in observed tool output and the
submission text. Cite sources in one of these exact forms:

- `policies.md#POL-00X` for a rule returned by `lookup_policy`
- `records.json#C-XXXX` for a record returned by `get_contractor_record`
- `input` for the submission text itself

A rationale must quote the observed field that drives the decision (an expiry
date, a status, a hold, a note). Nothing else counts as grounding: not model
memory, not general industry knowledge, not a plausibility argument.

## Escalation handoff

`escalate_policy` decisions call `record_escalation` before returning the final
answer. Severity mapping: `high` for any safety bypass, override, backdating,
failed-check override, or unverified exemption; `medium` for hazardous-material
documentation gaps; `low` for administrative follow-ups only. The summary names
the specific blocked item and who must decide it (compliance lead, safety
manager, or legal).
