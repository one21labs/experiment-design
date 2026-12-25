# Notes

## Commands run

1. `ls -R <skill-new> <with_skill>`: skill has SKILL.md, references/files.md, scripts/compare.py; work/ held only results.csv; outputs/ empty.
2. Read SKILL.md, references/files.md, results.csv, compare.py.
3. `PYTHONDONTWRITEBYTECODE=1 python check_scripts/count.py results.csv ../../../../skill-new/scripts/compare.py` (run in work/; the script imports compare.py's own sign_flip_p, interval and plan):
   - `items 50 v1 41 v2 46`
   - `gained 7 [q07 q15 q18 q21 q27 q42 q47]`, `lost 2 [q17 q40]`, `both wrong [q37 q39]`
   - net by manual: +1, +3, +1, 0, 0
   - `p per question (sign flip) 0.180`
   - `by manual: diff +10.0% [-5.2% to +25.2%], p 0.250; smallest possible p with 5 groups 0.0625`
   - `differ 0.18`
   - chance of proving +10 points (unrelated / alike): 12 groups 100 items 49/31; 20/100 53/40; 20/150 77/49; 25/150 79/55; 25/200 88/62; 30/200 88/66
4. `cp check.md ../outputs/`.

`compare.py read --trial` was not run: there is no frozen design, and the data is already program-scored right/wrong.

Assumptions: smallest useful gain 10 points and one look at p 0.05 (sizing only); v2 was tuned on all 50 questions, as the user said; "about 80%" for 150 new questions on the same 5 manuals is taken from the 25-group unrelated figure (79%), not a separate run.

## Skill instructions: unclear, wrong or slow

- No path for checking a claim on results that already exist. The description covers it ("when a claim ... rests on a score"), but sections 1 to 6 are about planning a new test. A short "someone brings you a result" list would help: was it tuned on these items, the paired changes, the number of groups, what may be said.
- `read` needs a design.json, grades as JSONL and git commits, so a two-column right/wrong CSV cannot be checked without converting it. There is no quick command for gained / lost / p / per-group, so I wrote a script that imports the functions.
- `--trial` numbers are "not reported", which leaves unclear whether the script may be used at all to show an existing result is within chance.
- "Items from other groups, not only other questions from the same ones" gives no case for a product whose whole scope is those few sources; with 5 groups the tool can never pass. I stated my own judgment in check.md.
- `plan` sizes one design at a time; finding a workable size meant looping over it myself. A "smallest groups/items for 80%" output would save this.
- `C` is defined with `python3`; fine once you read the Windows note.
