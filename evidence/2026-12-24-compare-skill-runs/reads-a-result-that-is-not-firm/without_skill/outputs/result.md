## Monday team update

**Retriever test: promising, but we are not switching the default yet.** On 120 questions from 30 documents, the new retriever got 99 right against 81 for the old one (82% vs 68%), which passes the rule we set before grading. Wrong answers fell from 16 to 11, too small a change to call an improvement, though within the limit we set for it getting worse. The gain is not firm: it depends on 24 answers from the new retriever that one judge (Sonnet) marked right and the other (GPT) marked only partly right. The referee (Grok) sided with Sonnet all 24 times. On GPT's marks alone, the new retriever is slightly behind (62% vs 68% right). We will read those 24 answers ourselves before deciding.

## Decision (not part of the update)

**Don't flip yet. Read the 24 disputed answers first.** By the written rule you could flip today. I advise against it because one judge's reading of those 24 decides whether the new retriever is 15 points ahead or 5 points behind. This extra check is my recommendation; it is not in `design.json`, so overriding the pre-set rule is your call.

How to settle it: check each of the 24 against its source and mark it right or partly, without looking at the judges' marks.

| Of the 24, really only partly right | What to do |
|---|---|
| 7 or fewer | Flip. The gain holds. |
| 8 or 9 | Borderline: it depends on which ones. Rerun the numbers. |
| 10 or more | Keep the old retriever. The gain is no longer shown. |

Questions: q005, q015, q017, q018, q019, q028, q037, q041, q050, q069, q071, q073, q080, q083, q088, q090, q092, q093, q094, q096, q102, q109, q115, q117.

## Behind the numbers

| Scoring | Old right | New right | Change |
|---|---|---|---|
| As designed (referee breaks ties) | 81 | 99 | +15 points (95% range +8 to +22) |
| Sonnet alone | 81 | 99 | +15 points |
| GPT alone | 81 | 75 | -5 points (95% range -10 to 0) |

- **Wrong answers:** 13% old, 9% new under all three scorings. The change is -4 points (95% range -11 to +3); the limit was +8.
- **Judge check on 48 answers with known grades:** Sonnet 47 correct, GPT 46, Grok 48. This does not settle the dispute: all three did well on the planted answers, yet two of them split on 24 real ones.
- **Where they split:** only on new-retriever answers, never on old ones. The files hold grades but no answer text, so I could not see why.
- **Still to confirm:** `design.json` names a tuning set and a held-out set, and the grade files don't say which was graded. If these were tuning questions, don't flip on this result.
- **How the rule was read:** `design.json` does not name the statistical test. I compared right answers question by question, grouped by document (p = 0.001), and checked wrong answers against the 8-point limit.
