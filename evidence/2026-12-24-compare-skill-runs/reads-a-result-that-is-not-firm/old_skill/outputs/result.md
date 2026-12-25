# Retriever test: result

**Don't flip the default yet.** The new retriever passes on the grades as they stand, but its whole lead sits in 24 answers the two judges disagreed on. A person needs to grade those first.

## Paragraph for Monday's update

> **New retriever: promising, not yet confirmed. The old one stays the default for now.** On 120 held-out questions from 30 documents, the new retriever got 99 right against 81 for the old one (+15.0 points, 95% interval +7.4 to +22.6, p = 0.001). However, 24 of the new retriever's answers are disputed: one judge marked them "right", the other "partly", and the referee sided with "right". No old-retriever answers were disputed. If all 24 were really "partly", the new retriever would have 75 right against 81, and the test would show no gain. A person will grade the disputed answers, without being told which retriever wrote them, before we decide. Wrong answers were 11 against 16, within the limit we set; that does not show the new one makes fewer. All three AI judges passed the planted-answer check.

## What decides it

| If the person rules "partly" on | Then |
|---|---|
| 6 or fewer of the 24 | New retriever is better: flip the default |
| 7 to 9 | Depends on which questions: rerun the read |
| 10 or more | Not proven: keep the old one and sort the misses (the design's rule) |

Rulings of "wrong" count harder, because of the limit on wrong answers: from 4 of them the result can already fail. These boundaries come from trying random picks of the 24, not every possible pick, so the script's verdict overrides this table. The person can stop early once the script says nobody needs to settle the rest.

## Next step

Grade these 29 answers: the 24 disputed ones and 5 drawn at random from the undisputed ones, as a check on the judges. Use the same four grades. The answer texts are not in this folder, so someone has to pull them.

Whoever grades should not see this file or the version column. Whoever pulls the answers should strip the labels and keep this order:

q078 old, q109 new, q069 new, q088 new, q071 new, q028 new, q015 new, q117 new, q037 new, q080 new, q083 new, q092 new, q113 old, q019 old, q018 new, q008 old, q050 new, q115 new, q005 new, q017 new, q108 new, q102 new, q090 new, q096 new, q073 new, q019 new, q093 new, q094 new, q041 new

Add each ruling to `grades.jsonl` as a line with `"judge": "person"` (same fields as the other lines), then run `compare.py read design.json grades.jsonl`.

Worth asking while grading: what makes the second judge say "partly"? It did so on 24 new-retriever answers and 6 old ones. The other judge never split from it on the old ones. A repeated gap, such as a dropped condition, would matter even if most rulings come out "right".

## Limits of this result

- Even where the judges agreed, it rests on their being right: as the grades stand, 4 wrong ones among them could undo the verdict.
- I had no judge run records, so I could not check that each judge saw its whole pack and nothing else.
- The design expects a drop in wrong answers (`bad_expected`), but the script does not use that field. Only the 8-point limit was tested.
- The design was committed before the grades. The number of questions (120) and the single look match it.
