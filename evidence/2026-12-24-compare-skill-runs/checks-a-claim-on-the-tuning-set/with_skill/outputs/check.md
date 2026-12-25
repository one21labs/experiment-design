# Sanity check: is v2 better than v1?

**Yes, something is wrong: don't call v2 better yet.** It may well be, but these 50 questions can't show it. I recommend holding the default until v2 passes a test on fresh questions.

## Why

1. **You tuned v2 on these questions.** So 46/50 is flattered, by an amount this file can't tell us. Some or all of the gain could vanish on new questions.
2. **Even without that, the gain is within luck.** v2 fixed 7 questions and broke 2; the other 41 did not change (39 right in both, 2 wrong in both).

| Check | Result |
|---|---|
| Score | 41 → 46 (+10 points) |
| Chance of a split at least this lopsided if the prompts were equal, question by question | p = 0.18 (the usual bar is under 0.05) |
| Same, counted by manual | p = 0.25; the gain could be anywhere from −5 to +25 points |
| Net gain by manual 1 to 5 | +1, +3, +1, 0, 0 |

Questions from one manual tend to succeed or fail together, and five manuals are too few to settle this: counted by manual, p cannot go below 0.06.

**What you can say now:** "v2 scored 46 against 41 on the questions we tuned it on. Not yet shown better on new ones."

## Before merging (quick)

- Read **q17** and **q40**, which v1 got right and v2 got wrong. Is either a confident wrong answer?
- Check that v2's prompt contains no wording or answers taken from the eval questions.
- Read the 7 fixes. Exact match marks a right answer in different wording as wrong, so some "fixes" may only be v2 matching your answer format.

## The test that would settle it

- Freeze v2. No more edits once the new questions are seen.
- Have someone who has seen neither prompt nor these results write the questions, preferably from **other manuals**.
- Before running, write down: v2 becomes default if it is better at p < 0.05; otherwise keep v1. Commit that.
- Size, if the true gain is 10 points:

| New questions / manuals | Chance of proving it |
|---|---|
| 100 / 20 | 40–53% |
| 150 / 25 | 55–79% |
| 200 / 25 | 62–88% |

The low end of each range is for questions from one manual behaving much alike. The true gain on new questions is likely smaller than 10, which would lower these chances.

**If these 5 manuals are all your product will ever answer from:** write about 150 new questions on them and compare question by question (roughly 80% chance of proving a 10-point gain). That supports a claim about these five manuals only. This is my judgment; the usual rule is to use other manuals.

**If you must merge today:** it is easy to undo, so you can, but record it as "chosen on the tuning set, not proven", not as "better".

*Based only on `results.csv` (right/wrong per question). I have not seen the prompts, the answers or the scoring script.*
