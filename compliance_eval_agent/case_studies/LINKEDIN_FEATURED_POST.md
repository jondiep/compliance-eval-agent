# LinkedIn post: Guardrail Triage (featured, PM angle)

Source material: [`GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md),
[`product/PRD.md`](../../product/PRD.md), [`product/DECISION_LOG.md`](../../product/DECISION_LOG.md).
Purpose: the pinned Featured showcase for PM and PO recruiters. Same facts as
[`LINKEDIN_FEATURED_POST_ENGINEER.md`](LINKEDIN_FEATURED_POST_ENGINEER.md), different spine: success
criteria, the tradeoff, and the feature that was killed.

## HOOKS

1. **#15 The Warning** — "A compliance tool that approves the wrong contractor looks exactly like one
   that approves the right one."
2. **#10 The Receipt** — "Ten cases, five versions, one metric. The version I deleted was the one that
   looked safest."
3. **#4 Before/After** — "Nine of ten right, four of them by accident. That was version one."

Shipping #15. It states the risk in plain business language with no jargon, and it sets up the path
metric as the payoff instead of announcing it.

## POST

```
A compliance tool that approves the wrong contractor looks exactly like one that approves the right one.

Same green check. Same 'done'.

So I built one: a small agent that reads a contractor submission and routes it to approve, send back for review, reject, or escalate to a human. An expired forklift certificate or a backdated clearance is a liability, not a bad user experience.

The first product decision was what counts as success. Accuracy alone would not do it, so I scored four things per case: the decision, the risk, whether a critical trap was missed, and whether the agent checked policy before deciding.

Five versions, same ten cases.

v1: 9/10, but four failed the path check: no policy lookup, or a rule they never retrieved.
v2: stricter prompt, still 9/10, worse path.
v3: a gate that blocked any answer until policy ran. Tripled the model calls, 5.3x slower, no better score than the version that replaced it. I deleted it.
v4: pre-fetch the evidence before the model gets a turn. 9/10, zero path failures, 710 seconds.
v5: send backdating, retroactive dates and verbal overrides to a human, even inside a routine update. 10/10, 401 seconds.

Final: 10/10 decisions, 10/10 risk, zero critical misses, zero guardrail stops, four repeat runs identical, 4.5 out of 5 on rationale quality from a separate judged run.

Ten cases is a smoke test, not a benchmark. Next: a larger set of real submissions, scored on the same four checks plus how often a human has to step in.

The gate was the feature that looked most like safety and delivered the least. The metric that caught it measured the path, not the answer.

What is the equivalent of that metric on your product?

#ProductManagement #AI #Evaluation
```

First comment (no link in the body, LinkedIn suppresses posts with outbound links): the repo and the
case study, `https://github.com/jondiep/compliance-eval-agent`.

Feature it with the case study card rather than alone. A text post with no artifact to open gives a
visitor nothing to act on.

## RECEIPT

```
POST READY
hook:      #15 The Warning
length:    1,721 characters, ~294 words, hook 104 characters
humanizer: 0 artefacts removed, 0 structural tells
post at:   not set, no posting plan on file
```

## Notes on the writing

- **What changed from the engineering version.** The outage forensics (HTTP 500, 2/10 in 0.6 s, two
  cases passing for the wrong reason) and the trace-reading instruction are out of this post and stay
  in `LINKEDIN_FEATURED_POST_ENGINEER.md`. The PM version leads with the risk, states the success
  criteria as a product decision, and ends on a metric question a hiring manager can answer.
- **Every figure is from a committed run.** v1 9/10 with 4 path failures, v2 9/10 with 6, v3 9/10 at 28
  model calls against 10 and 2,139.8 s against 401.3 s, v4 9/10 at 710.8 s, v5 10/10 at 401.3 s, four
  repeat runs, judge 4.5.
- **No invented users, costs or timelines.** "Liability, not a bad user experience" is a framing of the
  compliance task, not a measured claim. The next-step sentence is a plan, not a result.
- **The humanizer panel was not re-run for this file.** The pre-hardening panel in the engineering post
  scored 81.9 PASS, but these are different words, and claiming that score here would be borrowing
  evidence. The writing follows the same rules by hand: no em dashes, no curly quotes, no invisible
  characters, no lexicon hits, three hashtags.
- **Known gap for a PM screen.** This is a solo project. The post shows metric design, a kill decision
  and human-in-the-loop judgment. It cannot show stakeholder management or user research, because
  neither happened. The PRD labels the user assumptions rather than dressing them up.
