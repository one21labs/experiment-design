# Yes: this result can't show v2 is better

**You tuned v2 on the same 50 questions you scored it on.** You improved it until it did well on them, so 46/50 is likely higher than what it would get on new questions. How much higher is unknown. v1 presumably didn't get the same tuning (I assumed so), so the comparison favours v2.

**Fix before making the claim:** score v1 and v2 once on new questions that played no part in writing v2. Don't edit v2 after seeing the results; if you do, those questions are used up too.

## What the file shows

| | Result |
|---|---|
| Score | v1 41/50, v2 46/50 (+10 percentage points = 5 questions) |
| Questions that changed | v2 fixed 7, broke 2 |
| Could it be luck? | Yes. A paired test (exact McNemar) gives p = 0.18, above the usual 0.05 |
| Where the gain is | Manual 2: 5 to 8. Manual 1: 9 to 10. Manual 3: 9 to 10. Manuals 4 and 5: no change |

The p-value ignores the tuning, so the real evidence is weaker than it suggests.

Most of the net gain (3 of 5 questions) is in manual 2. v2 may have fixed something specific to that manual or those questions rather than become better overall.

## Also check

- **v2's text:** remove any wording, example or fact taken from the eval questions or their answers.
- **The 9 changed answers** (fixed: q07, q15, q18, q21, q27, q42, q47; broke: q17, q40). Exact match can mark a right answer wrong over format. Are the 7 fixes better content, or only better formatting? Are q17 and q40 real errors?
- **Repeat runs:** if the model's output varies between runs, run each prompt a few times. I only have one result per question.

## How many new questions

- **50 new ones** remove the tuning bias and would expose a big drop. They probably won't settle a 10-point difference.
- **About 140** give a good chance (80%) of detecting a true 10-point gain, assuming the two prompts disagree as often as they did here. A 5-point gain needs about 560.

Write them without looking at v2's answers, ideally by someone else or from real user questions. If the product will meet other manuals, include one v2 has never seen.

## Merge or not?

- **Low stakes and easy to revert:** merging is reasonable. v2 scored higher and nothing here shows it is worse. Describe it as "scored higher on the tuning set; not yet verified on new questions".
- **Wrong answers are costly:** wait for the new-question run.

*Not checked: the prompts, the model's answers and the scoring script were not provided. This rests on `results.csv` and your description.*
