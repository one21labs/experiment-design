# Commands run (all in ...\without_skill\work)

1. `ls -laR work; python -c "import numpy, scipy; ..."`
   - Working folder empty. numpy 2.4.0, scipy 1.16.3.

2. Wrote `swap_test.py`, then `python swap_test.py tables` (first version: critical excess 2, sizes 200/250/350)
   - 80% power, margin 5, equal models: 248 tickets at 10% differing, 371 at 15%.
   - Critical gate with excess 2 passed equal models only 75-82%, so it was loosened to 3 and the middle size moved to 300.

3. `python edit.py && python swap_test.py tables && python fake.py && python swap_test.py pilot|decide <fake>.csv`
   (edit.py applied the changes above; fake.py made made-up grade files)
   - Exact quality-rule pass, 200 to 350 tickets: equal 55.6-89.1%; 2 points worse 28.2-52.7%; 5 worse 4.7-5.0%.
   - Quality x critical gate, equal models: 64-69%.
   - Critical gate at N=300, Opus 2%: Haiku 4% passes 28%, 8% passes 0%.
   - Pilot early stop on net loss: 0.9% if equal, 62.5% if 15 points worse.
   - fake_pilot_equal: "GO ON ... final N = 200"; fake_pilot_bad: "STOP. Haiku net loss 7".
   - fake_300_equal: "SWITCH"; fake_300_bad: "DO NOT SWITCH ... net loss 18, allowed 6".
   - `decide` on 50 tickets refused ("only read at N = 200, 300 or 350"), exit code 1, as intended.

4. `python check.py` (simulated two-step design; margin-10 check)
   - Differ 8-15%: equal models pass quality 83.0-73.2%; 5 points worse 4.8-5.1%; mean N 239-320.
   - Margin 10, N=100: equal passes 80-90%.

5. `python edit2.py && cp plan.md swap_test.py ../outputs/`
   - Fixed two statements in plan.md and added the two-step figures; both files copied.

Not done: no model was called and no real ticket was read; no prices were looked up.
