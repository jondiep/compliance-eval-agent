# Roadmap

Nothing on this page is built. It is ordered by what would change a decision, not by what is easiest to
demo, and the ranking below is explicit so it can be argued with.

## Now: make the current claim defensible

- **Fix the three known rationale defects.** `tc_06` names `POL-005` where the lookup returned
  `POL-008`; the `tc_04` rationale says "active safety violation" while the decision is
  `needs_review`; `tc_07`'s topic query misses "fraying". The first two are prompt and wording fixes;
  the third changes retrieval and needs its own measured run.
- **Add a retrieval check to the rubric.** Path compliance currently proves a lookup happened and the
  cited IDs were returned. It does not prove the *right* rule was retrieved, which is what `tc_07`
  exposed.

Why now: each of these is a case where the decision is right and the evidence behind it is weak. That is
the exact failure the product exists to prevent.

## Next: turn ten cases into evidence

| Step | Hypothesis | Success looks like | Cost |
| --- | --- | --- | --- |
| Expand to 50+ labelled cases | The 10/10 holds outside the original slices | Accuracy stays at or above 0.95 with zero critical misses | Labeling time, the main constraint |
| Measure human escalation rate | Escalation is an exception path, not the default | A rate low enough that a coordinator absorbs it in a day | Needs a pilot queue or a simulated one |
| Price a decision | Local inference is cheaper than reviewer time at this volume | A cost per decision that includes hardware and 40.1 s of latency | Hardware accounting |
| Judge every run, not one | The 4.5 is representative | Judge mean stays above 4 with no rationale citing an unreturned rule | Runtime roughly doubles |

Why in this order: coverage first, because every other number inherits the sample. Then the operating
metric, because a product that escalates a third of its queue is a different product. Then cost, which
is only meaningful once volume is known.

## Later: become a product rather than a proof

- **Reviewer interface.** A queue view showing the decision, the cited rules, and the one-click
  override. Without it, the human side of the handoff is a JSON file.
- **Feedback loop.** Log reviewer overrides, and use the disagreements as the next evaluation set. This
  is how the suite stops being mine and starts being the operator's.
- **Policy versioning.** Bind every decision to the policy version it was graded against, so a manual
  change does not silently stale the evaluation.
- **Retrieval upgrade.** Replace the keyword topic query with something that handles paraphrase, once
  there is a labelled set large enough to measure the change.

## How the order was decided

RICE: `Reach × Impact × Confidence ÷ Effort`. Every input is a **judgment estimate, not a measurement**,
which is why the overrides matter as much as the scores.

- **Reach (1-10).** The share of the current evidence the item affects, scored out of 10. There are no
  users to count, so reach is measured against the ten cases and the four decisions they cover.
- **Impact (1-5).** How much the item moves the north star: correct decisions that were also earned.
- **Confidence (0-1).** How sure I am of the reach and impact estimate, not of the work.
- **Effort (person-weeks).** Build plus measurement plus documentation. Measurement is usually the
  larger half.

| Item | Reach | Impact | Conf. | Effort | RICE |
| --- | --- | --- | --- | --- | --- |
| Fix the three rationale wording defects | 10 | 3 | 0.95 | 1 | **28.5** |
| Add a retrieval check to the rubric | 10 | 4 | 0.90 | 2 | **18.0** |
| Expand to 50+ labelled cases | 10 | 5 | 0.90 | 6 | **7.5** |
| Judge every run, not one | 8 | 3 | 0.80 | 3 | **6.4** |
| Price a decision in money | 6 | 3 | 0.70 | 2 | **6.3** |
| Upgrade retrieval past keyword matching | 8 | 4 | 0.60 | 6 | **3.2** |
| Measure human escalation rate | 10 | 4 | 0.60 | 8 | **3.0** |
| Policy versioning | 4 | 4 | 0.70 | 5 | **2.24** |
| Reviewer interface | 9 | 5 | 0.50 | 12 | **1.88** |
| Reviewer feedback loop | 7 | 4 | 0.50 | 8 | **1.75** |

## Where the score is wrong, and why

RICE cannot see a dependency, and three of these items are gated by access rather than by value.

- **Escalation rate scores 3.0 but sits in Next.** It needs a pilot queue, and the score cannot express
  "blocked on something outside the repo". It is the most important unmeasured number in the product, so
  it stays visible while it waits.
- **The reviewer interface scores 1.88 and stays Later.** Building a queue view before the escalation
  rate exists would mean designing for a number I do not have. The UI should follow the measurement, not
  lead it.
- **Retrieval upgrade scores 3.2 but waits behind expansion.** Its confidence is 0.60 precisely because
  ten cases cannot tell me whether keyword matching is the real constraint.

The rule underneath the table: **cheap and certain first, then the instrument, then anything that needs
access.**

## What I would cut

With four weeks rather than an open calendar, the committed slice is the two cheapest items plus the one
that makes every later number trustworthy: fix the wording defects, add the retrieval check, expand the
labelled set.

Cut, with a reason rather than a shrug: the **reviewer interface** needs the escalation rate and a user;
the **feedback loop** needs reviewer overrides that do not exist yet; **policy versioning** protects an
evaluation still too small to protect; the **retrieval upgrade** waits until the expanded set can prove
retrieval is the constraint rather than assuming it.

## What would change the ranking

| Signal | Effect |
| --- | --- |
| A confirmed critical miss as the set grows | Expansion jumps to the top; the approved class narrows before anything else ships |
| Pilot access with a real queue | Escalation rate and reviewer interface move to Now together |
| Reviewers overturning escalations in one direction | The decision contract gets revisited before any UI work |
| A hosted model clearly beating the local one on the same harness | Pricing moves up and the local-model decision reopens |

## What would make me kill or reshape this

- **Escalation rate stays high after two iterations.** If the human ends up owning most submissions,
  the product is a triage assistant for a person who was already doing the work. Reshape it as
  pre-sorting, not decisioning.
- **Critical misses appear as the set grows.** One confirmed false approval in the expanded set means
  the contract or the retrieval is wrong, and the honest move is to narrow the approved class rather
  than tune the prompt.
- **A hosted model clearly beats the local one on the same harness.** Then the local choice was
  ideology, not product, and the cost case has to be re-made rather than defended.
- **Reviewers do not trust escalations.** If a coordinator re-checks every approved case anyway, the
  product has not reduced their work, and the value proposition needs rewriting before the code.

## Explicitly not on the roadmap

Authentication, multi-tenancy, a policy editor, model fine-tuning, and any integration with a live
queue. Each is a real question for a deployed product and none of them can be answered honestly before
the sample and the escalation rate exist.

This document is not a capacity plan and not a commitment to dates. The effort column is an estimate in
person-weeks for one person, and the table should be re-scored when the sample changes, because most of
the confidence values move with it.

---

**Related:** [README](../README.md) · [PRD](PRD.md) · [Decision log](DECISION_LOG.md) ·
[Metrics](METRICS.md) · [Technical appendix](../compliance_eval_agent/case_studies/GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md)
