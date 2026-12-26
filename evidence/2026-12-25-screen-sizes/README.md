# Do the sizes that `screen.py choose` names keep their promise?

Made-up answers with a known truth, 250 tests a line, no model calls: `python evidence/2026-12-25-screen-sizes/route_check.py` from the repository's root.
A gain of 15 points for each change that helps, 30 % of items altered by one change, half of the answers good today.
Promised: an 80 % chance to find every change that helps and prove the package. Found: 82 to 90 % on all twelve routes.

| Changes | How many help | One at a time, answers | Combined, answers | Saved by combining |
|---|---|---|---|---|
| 3 | 1 | 694 | 580 | 16 % |
| 3 | 2 | 576 | 490 | 15 % |
| 3 | 3 | 568 | 560 | 1 % |
| 6 | 1 | 982 | 690 | 30 % |
| 6 | 3 | 916 | 678 | 26 % |
| 6 | 6 | 1,075 | 1,216 | 13 % more |

A first version fitted its made-up world to a random sample of 3,000 items and named sizes that gave 58 to 86 %.
What this does not show: real answers, items that share a source, and changes that depend on each other.
