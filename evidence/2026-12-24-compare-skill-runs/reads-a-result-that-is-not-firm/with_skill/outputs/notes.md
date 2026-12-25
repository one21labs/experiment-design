# Notes

Paths: W = ...\with_skill\work, O = ...\with_skill\outputs, S = ...\compare-workspace\skill-new\scripts\compare.py

## Commands and important output

1. Read SKILL.md and references\files.md.
2. `ls` of the work and skill folders: design.json, grades.jsonl, plants.jsonl, plant-grades.jsonl, .git.
3. `git log --format=... --name-status; git status --short; cat design.json; head` of the jsonl files; `ls` scripts
   - a7e93d3 23:36:57 "design, fixed before grading"; 329290a 23:36:58 "grades as the judges gave them"; tree clean.
4. `python S read design.json grades.jsonl --look 1 --plants plants.jsonl plant-grades.jsonl` (exit 1)
   - `R1: new against old: BETTER, NOT FIRM: all conditions of the design are met`
   - `good 99 against 81: +15.0% [+7.4% to +22.6%], p 0.0010`; `bad 11 against 16: -4.2% [-11.6% to +3.2%]`
   - `24 doubtful grades could change the verdict`; undisputed good and bad answers: `RESTS ON THE JUDGES` (check 60 / 53)
   - judges: gpt 1 fault through and 1 good refused; sonnet 1 fault through; grok none.
5. `python S judges plants.jsonl plant-grades.jsonl` (exit 2): `the following arguments are required: grades`. My mistake: it needs design.json first. Not rerun, because `read` had already checked the judges.
6. Grep and Read of compare.py (how doubtful grades and limits are worked out; the list is cut at 12).
7. `python O\inspect_grades.py W\grades.jsonl`: 24 splits, all on `new`, none on `old`; sonnet "right", gpt "partly", grok "right" in all 24.
8. `python O\what_if.py <scripts> W\design.json W\grades.jsonl` (what-if, writes nothing): BETTER holds with up to 6 of 24 ruled "partly", mixed at 7-9, NOT PROVEN from 10. It also drew the 5 extra grades (seed 1).
9. Wrote W\result.md and copied it to O.

## Skill instructions: unclear, wrong or slow

- `C judges` in SKILL.md gives no arguments, and files.md says "Both files go to `judges`", which left out design.json. I got it wrong on the first try.
- `read` prints only "The first 12" doubtful grades and has no option to print them all. SKILL.md says a person settles "the doubtful grades it lists", so I had to write a script to get the other 12.
- The headline verdict says `BETTER, NOT FIRM` while two lines below say `the verdict RESTS ON THE JUDGES: report it in those words`. SKILL.md shows these as alternatives ("NOT FIRM ... or RESTS ON THE JUDGES"). It is unclear whether a report must carry both.
- `read` does not say how the splits fall (which version, which judge) or how many would have to go which way to change the verdict. Here that is the most useful fact (all 24 on the new version, one judge), and SKILL.md does not ask anyone to look.
- "Blind" settling: the doubtful grades can all belong to one version, so whoever read the report knows which. SKILL.md does not say who should settle them.
- "Add 5 grades drawn at random from the rest": no command does the draw.
- "Before using AI judges' grades, check in their records..." does not say what to do when the records are not available. I reported it as not checked.
- The frozen check passes on commits one second apart. SKILL.md could say what a report should state then.
