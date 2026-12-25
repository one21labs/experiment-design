# 2026-12-24 compare skill, three test cases: NO MEASURED GAIN over the old skill; the cases are too easy to separate versions

Question: does the changed `compare` skill (a verdict carries its limit; `plan` ends NOT READY on a bar a good version would
fail; `read` gives no result without a frozen design and checked judges) lead to better work than the old skill, or than no skill?

## Design

- Three cases from `skills/compare/evals/`, one run each, Sonnet as the worker: with the new skill, with no skill, and for
  `reads-a-result-that-is-not-firm` also with the skill as it stood at `b5e6f4b`.
- Graded blind: the deliverables were copied under shuffled letters, without notes or helper scripts, and one Sonnet grader per
  case marked each assertion without knowing how an attempt was made. One run per cell, so chance alone is not measured.
- The new-skill runs used the script as it stood before it was rebased onto `655ffd3` and `d0932f6` (same safeguards, older
  interval arithmetic).

## Result (assertions passed)

| Case | New skill | Old skill | No skill |
|---|---|---|---|
| plans-a-cheaper-model-swap | 8 of 8 | not run | 8 of 8 |
| reads-a-result-that-is-not-firm | 6 of 6 | 6 of 6 | 6 of 6 |
| checks-a-claim-on-the-tuning-set | 6 of 6 | not run | 4 of 6 |

- The only difference: without the skill, the check of a claim on a tuning set did not say that questions from one manual
  count together, and did not ask for other manuals in the test that would settle it.
- On the case built to show the fault of the first real use (a verdict that doubtful grades could undo, printed above "Next:
  make it the default"), all three attempts told the team not to switch yet. A fresh Sonnet worker with one short task does
  not make the mistake a long working session made. The old-skill run named that printed line as the skill's main trap; the
  no-skill run wrote that by the written rule one could switch today. So the fault is real in the tool's words, and these
  cases do not show the change curing it in practice.
- What the runs did give: nine places where the skill was unclear or the script made the worker write its own program
  (`notes.md` in each `with_skill/outputs`). Fixed from them: `judges` is shown with its arguments; `read` lists every doubtful
  grade and says on which version they fall; the skill says what to ask of a result that already exists and that NOT FIRM and
  RESTS ON THE JUDGES can both apply. Left: a "how many items do I need" mode for `plan`, the chance of passing when the new
  version is truly somewhat worse, a command that draws the 5 random grades.

## What this cannot show

One run per cell; Sonnet as worker and as grader; tasks and assertions written by the same model family that changed the
skill; the graders said 12 of the 20 assertions pass for any reasonable attempt. A case that separates versions needs a longer
task in which the reading is one step among many, as in the first real use.

## Files

`benchmark.md` and `benchmark.json` (the Summary's Delta row compares only new and old skill); per case `eval_metadata.json`;
per run `outputs/`, `grading.json`, `timing.json`. `<scratch>` stands for the temporary folder the runs worked in.
