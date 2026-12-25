# Retriever test: result

**Don't flip the default yet.** The new retriever looks better, but the gain depends on 24 answers the two judges disagreed on.

## For Monday's team update

> **New retriever: promising, not yet settled. The default stays on the old one for now.** On 120 questions in 30 groups, the new retriever got 99 right against 81 for the old one (+15.0 points, 95% interval +7.4 to +22.6, p = 0.001). Bad (wrong) answers were 11 against 16 (−4.2 points, interval −11.6 to +3.2), inside the 8-point limit on any increase; that is not proof of fewer bad answers. The test reads **BETTER, NOT FIRM**, and it also **RESTS ON THE JUDGES** (AI graders, whose agreed grades a person has not checked). The two main judges split on 24 answers, all from the new retriever: one said "right", the other "partly". The third judge sided with "right" every time. If enough of those are really only partly right, the gain is no longer proven. Next: a person grades them blind, and we decide then.

## What would settle it

| Of the 24, a person rules "partly" | Result |
|---|---|
| 0 to 6 | still BETTER |
| 7 to 9 | depends on which answers |
| 10 or more | NOT PROVEN |

This table is a what-if I ran on the grades, not a test result. If all 24 were "partly", the new retriever would have 75 right against 81.

1. Have someone who **has not read this note** grade the answers blind, a few at a time. They need each question, its source and the answer, with the retriever's name hidden. The answer texts are not in this folder.
   - The 24, all answers from `new`: q005, q015, q017, q018, q019, q028, q037, q041, q050, q069, q071, q073, q080, q083, q088, q090, q092, q093, q094, q096, q102, q109, q115, q117
   - 5 others drawn at random, mixed in as a check on the judges: q019 (old), q078 (old), q113 (old), q108 (new), q008 (old)
2. Add each grade to `grades.jsonl` as a line with `"judge": "person"`, commit, and run the reading again (`compare.py read design.json grades.jsonl --look 1 --plants plants.jsonl plant-grades.jsonl`).
3. If it still reads BETTER, make the new retriever the default, as the design says. If not, keep the old one and look at the misses.

Even then it will say **RESTS ON THE JUDGES** unless someone also checks a much larger sample of the agreed grades (60 for good answers, 53 for bad). Report it in those words.

## Checked, and not checked

- All three judges passed the 48 planted answers (`sonnet` missed one, `gpt` two, `grok` none; the limit is 3 of each kind).
- The design is committed before the grades and unchanged. The two commits are one second apart, so git shows their order, not that the design was written before grading started. Confirm that before quoting the result.
- Not checked, because the records are not here: that each judge received the whole pack and opened nothing else, and that the final questions were kept apart from any used to tune the retriever.
