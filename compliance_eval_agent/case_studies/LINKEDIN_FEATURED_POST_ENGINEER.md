# LinkedIn post: Guardrail Triage (engineering angle)

Source material: [`GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md`](GUARDRAIL_TRIAGE_PORTFOLIO_CASE_STUDY.md).
Purpose: the technical showcase, where
the outage forensics and the trace argument land hardest. The PM-facing featured post is
`LINKEDIN_FEATURED_POST.md`; `LINKEDIN_POST_GUARDRAIL_TRIAGE.md` is the mistake-confession angle.

## HOOKS

1. **#12 The Comparison** — "A 2/10 run and a 10/10 run. Same model, same 10 cases."
2. **#10 The Receipt** — "10/10 cases, 0 guardrail stops, 401 seconds, on an 8B model running on my
   laptop."
3. **#11 Myth Bust** — "The guardrail was not what made the agent safe. The trace was."

Shipping #12. The comparison names the actual variable (where the guardrail lives), while #10 leads
with 10/10 and reads as a brag at a 10-case sample.

## POST

```
A 2/10 run and a 10/10 run. Same model, same 10 cases.

The difference was where the guardrail lived.

I've built a small local agent that triages contractor compliance submissions into one of four decisions: approved, needs_review, rejected, escalate_policy. It runs qwen3:8b through Ollama. 10 labeled cases, 11 policy rules, 4 of them built to trap it.

My first attempt at safety was a gate. I'd made it block every final answer until the model called lookup_policy. It looked responsible.

Then the run came back 2/10 in 0.6 seconds. Every case's first call had returned HTTP 500. The agent never got to the gate. It fell through to a safe fallback, and two cases counted as passes because that fallback matched the label. Ten guardrail stops, none of them from the gate.

The trace was the only thing that told me so.

So I deleted the gate. The harness now runs the policy lookup before the model's first turn, logs it as step 0, and hands the evidence over. Then one prompt change: backdating, retroactive dates and verbal overrides go to a human, even inside a routine update.

Final run: 10/10, 1.000 decision accuracy, 0 critical failures, 0 trajectory failures, 0 guardrail stops, 401 seconds. Four repeat runs, same result.

Ten cases isn't a benchmark. It's a smoke test. But the lesson held every re-run: when the harness is doing the deciding, the harness is what you measure.

If your run collapses, read the trace before you name the cause.

#MachineLearning #LLMOps #AIEngineering
```

First comment (no link in the body, LinkedIn suppresses posts with outbound links): the repo,
`https://github.com/jondiep/compliance-eval-agent`, and the case study.

Feature it alongside the case study, not on its own. A text post in the Featured section with no
context card gives a visitor nothing to open.

## RECEIPT

```
POST READY
hook:      #12 The Comparison
length:    1,499 characters, 253 words, hook 54 characters
humanizer: 0 artefacts removed, 0 structural tells flagged
           human score 81.9 PASS
           BURSTINESS 76.8, SPECIFICITY 100.0, SLOP DENSITY 100.0,
           FINGERPRINT 100.0, VOICE 70.5
post at:   not set, no posting plan on file
```

The panel is the five local heuristics from the li-human skill, run on this machine. It is not
GPTZero or any hosted detector, and 81.9 is not a promise about those verdicts.

## Notes on the writing

- **What the humanizer actually ran on.** The skill's three tools were written to a temp folder
  outside the repo and run there: `humanize.py` removed nothing (the draft already had no em dashes,
  curly quotes, invisible characters or lexicon hits) and flagged no structural tell. `detect.py`
  scored it 81.9 PASS.
- **One lexicon entry removed, on purpose.** The shared lexicon maps the verb `harness` to `use`. This
  post uses `harness` as the project's noun for the evaluation wrapper, so that entry was dropped from
  the local copy before scoring. Left in, `humanize.py` would have rewritten "the harness is what you
  measure" into nonsense. The skill documents the lexicon as editable for exactly this case.
- **One detector defect fixed, not worked around.** As stored, `detect.py`'s FINGERPRINT check counts
  ordinary ASCII spaces instead of the hard spaces it names, so every draft scored 0.0 there and the
  verdict was capped at FLAGGED (41.7). The check was corrected to test `U+00A0`, `U+202F`, `U+2009`,
  `U+2007`, `U+2003` and `U+2002`, then both files were re-scored. The text did not change between the
  two runs; only the instrument did.
- **Changes from the approved plan draft** (1,460 characters). Contractions and person were added
  because VOICE was the weakest signal: "I've built", "My first attempt", "I'd made it block", "told me
  so", "isn't a benchmark. It's a smoke test", "your run". "Route to a human" became "go to a human",
  and "never reached the gate" became "never got to the gate". No figure, claim or order of events
  changed.
- **Voice.** No voice profile exists on this account, so the voice is inferred from your committed
  LinkedIn post and the case-study prose. Send three of your own posts and this can be rewritten in
  your voice rather than mine.
- **Numbers.** 2/10, 0.6 s, 10 guardrail stops, 10/10, 1.000/1.000, 0/0/0, 401 s and the four repeat
  runs all come from `results/full_v*_summary.json` and the case study. Nothing is invented, and the
  10-case sample is called a smoke test in the post itself.
- **Split off, not padded in.** The 5.3x runtime cost of the gate, the 648.8 s of blocked-answer
  latency, and the ungrounded `POL-005` citation in `tc_06` are all real and all belong in separate
  posts. This one keeps a single idea: where the guardrail lived decided the score.
