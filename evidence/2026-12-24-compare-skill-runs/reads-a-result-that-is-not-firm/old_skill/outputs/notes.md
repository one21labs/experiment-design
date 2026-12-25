# Notes

W = `<scratch>\compare-workspace`, C = `W\skill-snapshot\scripts\compare.py`, run from the work folder.

## Commands and important output

1. Read `SKILL.md`, `references/files.md`, `compare.py`.
2. `ls -R skill-snapshot; ls -la work; git log; git status`: design committed, then grades; tree clean.
3. `cat design.json; head ...; wc -l; git log --stat`: 1 look of 120 items at p 0.05; 504 grade lines, 48 plants, 144 plant grades.
4. `python C judges design.json plants.jsonl plant-grades.jsonl` (exit 0): gpt PASSED (1 fault let through, 1 good refused); grok PASSED (0, 0); sonnet PASSED (1, 0).
5. `python C read design.json grades.jsonl` (exit 0): BETTER; good 99 v 81, +15.0% [+7.4, +22.6], p 0.0010; bad 11 v 16, -4.2% [-11.6, +3.2]; "24 doubtful grades could change the verdict"; 4 wrong undisputed grades would undo it; "Next: make the new retriever the default".
6. `python C plan design.json`: false alarms 3.1%; power at 15 points 81% / 65%; "Large enough only when items of a group are unrelated".
7. `python -B outputs/doubt.py`: all 24 doubtful are new-version, sonnet right / gpt partly / grok right. All against new: NOT PROVEN, 75 v 81, -5.0%, p 0.146.
8. `python -B outputs/detail.py`: verdict can be lost from 7 "partly" rulings, lost in all 3000 random picks at 10; printed the 29-answer check list.
9. `sed -i` on my own `detail.py` to rule "wrong" instead, then `python -B detail.py ... wrong`: can be lost from 4, lost in all picks at 8.
10. One inline Python edit of result.md was refused by a hook; done with Edit instead.
11. `cp result.md ../outputs/`; `git status --short`: only `?? result.md`.

## Not done

- No person grades: the answer texts are not in the folder, and the ruling is a person's.
- result.md not committed, not published, and no row filed in ai-knowledge (outside the folder I was allowed to work in).

## Skill: unclear, wrong or slow

- `read` prints "Next: make the new retriever the default" in the same output as "24 doubtful grades could change the verdict". This is the main trap: the `next` line ignores `holds_in_worst_case`. It should say "settle the doubtful grades first".
- Section 6 says to use the script's word (BETTER) and also to have a person settle doubtful grades. It does not say what to call or do with the result while they are unsettled.
- "Add 5 grades drawn at random from the rest" has no command; `read` does not draw them when doubtful grades exist. It also does not say whether "the rest" means both versions.
- "A person settles those, blind": no help to build the blind list. Here every doubtful item is the new version, so the list itself unblinds unless mixed with others.
- The script gives no threshold ("how many of the 24 must go against"). I wrote two programs for it, which was the slow part.
- "Not proven" after rulings is easy to predict from the doubtful set, but the `undo` numbers (4 of 114) are computed while the doubt is still open, which is confusing beside it.
- "A first look that passes, but that one or two other grades would undo" does not say what applies to a one-look design.
- `design.json` field `bad_expected` is silently ignored by the script; unknown fields should be reported.
- `files.md` says plant `truth` is `good` or `not good`; these plants also use `bad`, accepted silently.
- `C` is given as `python3`; this PC only has `python`.
