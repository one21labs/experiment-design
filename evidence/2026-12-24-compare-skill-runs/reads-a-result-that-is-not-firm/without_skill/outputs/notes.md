# Commands run

Folder: `...\without_skill\work`. No skill or plugin used.

1. `ls -la; git log --oneline; git status --short; wc -l *; cat design.json; head` of the three data files
   - Commits: `de87d2c grades as the judges gave them`, `ad0d82f design, fixed before grading`; tree clean.
   - 504 grade rows, 144 plant grades, 48 plants.
2. `cat plants.jsonl; cat plant-grades.jsonl; head -n 30 grades.jsonl`
   - Plants: 24 good, 12 not good (a condition left out), 12 bad.
3. Wrote `analyze.py`, ran `python analyze.py`
   - `PLANTS sonnet: 47/48` (plant-31), `gpt: 46/48` (plant-05, plant-40), `grok: 48/48`
   - `rows 504, items 120, groups 30, duplicate rows 0`; `problems 0`; `disagreements {'new': 24}`
   - Design rule: `right: old 81 (67.5%) new 99 (82.5%) diff +15.0%; only-new 24 only-old 6; item sign test p=0.0014; group sign-flip p two=0.0010; bootstrap [+7.5%, +21.7%]`
   - `wrong: old 16 new 11 diff -4.2%; group p two=0.37; bootstrap [-10.8%, +2.5%]`
   - Sonnet alone: same as design rule. GPT alone: `right: old 81 new 75 diff -5.0%; group p two=0.146; bootstrap [-10.0%, +0.0%]`
4. Wrote `disputes.py`, ran `python -B disputes.py; git status --short`
   - `(sonnet, gpt, referee): ('right','partly','right'): 24`
   - `old grade on disputed items: not found 10, wrong 7, right 4, partly 3`; 20 documents
   - Worst choice of items: `stops holding at k=8 (+8.3%, p=0.064)`; best choice: `stops holding at k=10 (+6.7%, p=0.077)`
   - Untracked: `analyze.py`, `disputes.py`
5. Wrote `result.md`; `mkdir -p outputs && cp work/result.md outputs/; git status --short`
   - `result.md` copied; untracked: `analyze.py`, `disputes.py`, `result.md`. Nothing committed, no existing file changed.

# Assumptions

- Item grade = the two judges' shared grade, else the referee's.
- `design.json` names no test: used a paired comparison grouped by document (sign-flip, p < 0.05 two-sided); wrong rate checked against the +0.08 margin.
- The hold-the-flip advice goes beyond the pre-set rule and is labelled so in `result.md`.
