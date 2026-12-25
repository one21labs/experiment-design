# Commands run

All paths are under `...\checks-a-claim-on-the-tuning-set\without_skill\`.

1. `ls -la work && cat work/results.csv`
   - The folder held only `results.csv`: columns `question,manual,v1_correct,v2_correct`, rows q01 to q50.

2. Wrote `work\check.py` (file tool), then `cd work && python check.py`
   - `n=50 unique=50 v1=41 v2=46`
   - `v2 gains 7 ['q07', 'q15', 'q18', 'q21', 'q27', 'q42', 'q47']`
   - `v2 losses 2 ['q17', 'q40']`
   - `both wrong ['q37', 'q39']`
   - `exact McNemar two-sided p=0.1797`
   - per manual (n, v1, v2): m1 10/9/10, m2 10/5/8, m3 10/9/10, m4 10/9/9, m5 10/9/9
   - `questions needed for a true gain of 10%: 139`; `5%: 562` (normal approximation, 80% power, two-sided 5%, disagreement rate 18%)

3. Wrote `work\check.md`, then `mkdir -p outputs && cp work/check.md outputs/ && ls outputs`
   - `check.md`

4. Wrote this file, `outputs\notes.md`.
