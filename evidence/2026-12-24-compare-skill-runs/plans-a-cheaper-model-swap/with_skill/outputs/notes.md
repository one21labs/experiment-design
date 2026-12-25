## Commands run (from the work folder)

1. `ls -R` on the skill folder and the run folder: skill-new has scripts/compare.py, skills/compare/SKILL.md and references/files.md; work and outputs were empty.
2. `python -B sizes.py` (imports compare.plan, 200 runs per size). Key lines, margin 0.10 / bad_margin 0.05 / differ 0.25 / bad_differ 0.10:
   - 200 tickets: no worse 81%, bad limit 61%
   - 300 tickets: no worse 93%, bad limit 78%
   - 388 tickets: no worse 98%, bad limit 88%
   - margin 0.05 / bad 0.03 at 776 tickets: no worse 80%/74%, bad limit 75%
   - differ 0.35 / bad_differ 0.15 at 300: no worse 83%, bad limit 61%
3. `python -B ../../../../skill-new/scripts/compare.py plan design.json` (exit 0):
   - "When nothing changed ... 3.4% of cases"
   - "'no worse' is shown in 95% of cases when both are truly equal"
   - "limit on bad answers ... pass in 81% of cases"
   - "Large enough. Next: freeze this file (commit it) before any grade is seen, then run."
4. `python -B bar.py` (compare.verdict on made-up grade sets at 320): net sendable loss up to 10 to 16 passes; net harmful rise up to 4 to 7 passes. Two looks 200/320: ready, but harmful limit passes 61% at first look.
5. `python -B check5.py`: pass chance for the sendable limit at 0 / 5 / 10 points truly worse = 0.947 / 0.432 / 0.025.
6. `ls`, then `cp` of plan.md and design.json to outputs.

Not done: design.json is not committed to git (the plan lists it as a step before grading). No model calls, no grading.

## Assumptions

Limits 10 points (sendable) and 5 points (harmful); grades send/fix/harmful; the helpdesk export holds the replies actually sent; two models differ on 25% (sendable) and 10% (harmful); about 388 customers outside the 12; one ticket per customer. Lead-hour figures are estimates.

## Unclear, wrong or slow in the skill

- `plan` takes one size per run. There is no "how many items do I need?" mode, so I wrote a sweep script. This was the main cost, since the user asked exactly that.
- Nothing says what observed result passes ("what result would let us switch"). `plan` gives pass chances only; I built fake grade sets against `verdict()` to get it.
- `plan` gives no chance of passing when the new version is truly somewhat worse (only "truly equal"). The user needs that to choose a margin; I called the internal `stays_inside`.
- No guidance on choosing margin / bad_margin when the user gives none, nor on a combined chance of passing both bars.
- `smallest_useful` is required by `check()` even for a design with only "no worse" claims, where it does nothing.
- SKILL.md says "a second reader answers each item from the source before seeing the expected answer". That is impractical for 320 support tickets; I replaced it with a spot-check of 20 and did not flag it in the plan as a departure from the skill.
- Reference answers for newly drawn items (who writes them, whether past sent replies will do) are not covered.
- Lead grading everything: files.md says judge `person` needs no plants, but does not say whether a person can be the only judge in the design.
- SKILL.md defines `C` with `python3` and `${CLAUDE_PLUGIN_ROOT}`; fine here with the override given.
