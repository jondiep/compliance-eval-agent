# LinkedIn post: guardrail triage (alternate, mistake-confession angle)

Source material: [`GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md).
One idea: the run I blamed on a guardrail, the fix, and the 10/10 it led to. This is the alternate post;
the PM-facing featured post is [`LINKEDIN_FEATURED_POST.md`](LINKEDIN_FEATURED_POST.md), and the
engineering-angle version is
[`LINKEDIN_FEATURED_POST_ENGINEER.md`](LINKEDIN_FEATURED_POST_ENGINEER.md).

## HOOKS

1. **#3 Mistake Confession** — "I called it a guardrail regression. My traces say it was the model
   server."
2. **#12 The Comparison** — "A stricter system prompt vs one line of guardrail code. Both failed. The
   harness was the bug."
3. **#17 Time Anchor** — "My eval suite used to pass 9 of 10 cases in 17 minutes. It now passes 10 of
   10 in 6.7."

Shipping #3. The mistake is real, it makes a concrete claim in line 1, and the post is about what
actually happened: I published the wrong cause and had to re-read the trace to find it. #12 has no
verifiable pairing (#12 needs two comparable options, and v1 vs v2 both scored 9/10), and #17 is a time
saving nobody asked for.

## POST

```
I called it a guardrail regression. My traces say it was the model server.

I'd added a gate that blocked every final answer until the model called lookup_policy first. It looked like safety.

The run I wrote up as proof hit 2/10 in 0.6 seconds. When I re-read the traces, every case's first call to the local model had returned HTTP 500, so the agent never reached the gate. It fell back to needs_review/high ten times, and two of those counted as passes because the fallback matched the label.

The gate's recorded blocks sit in an earlier attempt that graded 8 of 10 cases: 3 required_tool_guard events (tc_04, tc_07, tc_09), all at step 1. In tc_07, one block, then the lookup, then an answer at step 4 of 5. No run logged a guardrail stop from the gate itself.

So I stopped negotiating with the model. Before its first turn, the agent now runs lookup_policy on a topic I pull from the submission, logs the call and the result as step 0, and hands that evidence over in the conversation. No loop, no nudging, no labels. That run came back 9/10, with zero guardrail stops and zero trajectory failures.

The last miss wasn't code. One submission bundled an address typo with backdated confined-space clearance, and the model rejected it. My prompt now sends backdating, retroactive dates and verbal overrides to escalate_policy even when they are wrapped in a routine update. 10/10 in 401 seconds.

If a run of yours collapses, read the trace before you name the cause. Mine was not the guardrail I blamed.
```

First comment (link goes here, not in the body): the case study with its six-row benchmark table (the
five iterations plus the re-measurement), the two `v3` attempts and the generated case studies.

## RECEIPT

```
POST READY
hook:      #3 Mistake Confession (rewritten after the trace check)
length:    1,509 characters
humanizer: 78.8 PASS was measured on the previous draft; this rewrite was not re-scored. The panel
           was run from a temporary install for the featured post, not for this text.
post at:   not set, no posting plan on file
```

The old panel numbers (BURSTINESS 78.1, SPECIFICITY 84.4, SLOP DENSITY 100, FINGERPRINT 100, VOICE 67.8,
overall 78.8 PASS) belong to the pre-correction text and are not claimed for this one. The writing rules
still hold by hand: no em dashes, no curly quotes, no invisible characters, first person, and numbers
only from the run files.

## Notes on the writing

- No voice profile exists for this account (`files/voice.md` / `~/.claude/linkedin/voice.md` absent), so
  the voice here was inferred from the case-study prose. Send me three of your own posts and I will
  rewrite this in your voice instead of mine.
- Two ideas were split off, not padded in: the reconciliation of the `tc_04` rationale wording, and the
  `POL-005` fabricated citation in `tc_06`. Those belong in a separate post about trace honesty.
- No numbers are invented. 9/10, 2/10, 0.6 s, 5 steps, 8 of 10, 401 s and 10/10 all come from the run
  summaries, the two `v3` attempts and the generated case studies.
- This version corrects the earlier draft, which repeated the case study's pre-correction claim that the
  gate blocked twice and spent the budget. The traces do not support that.
