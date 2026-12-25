# Files of a compare test

## design.json

```json
{
  "question": "Does the new search replace the old one?",
  "grades": ["right", "partly", "wrong", "not found"], "good": ["right"], "bad": ["wrong"],
  "judges": ["j1", "j2"], "referee": "ref",
  "sets": {"tuning": "tuning.jsonl", "held_out": "final.jsonl"},
  "comparisons": [
    {"name": "D1", "base": "old", "new": "new", "claim": "better", "bad_margin": 0.05,
     "if_shown": "ship the new search", "if_not_shown": "keep the old one and look at the misses"},
    {"name": "D2", "base": "new", "new": "new-small", "claim": "no worse", "margin": 0.10, "bad_margin": 0.05,
     "if_shown": "use the small model by default", "if_not_shown": "keep the large one"}
  ],
  "looks": [{"items": 100, "p": 0.02}, {"items": 160, "p": 0.042}],
  "groups": 47, "differ": 0.30, "bad_differ": 0.10, "smallest_useful": 0.15,
  "seconds": {"old": 15, "new": 32, "new-small": 16}
}
```

- `differ`: share of items that are good in one version and not in the other. Take it from an earlier test; 0.2 to 0.35 is common
  between versions, 0.05 to 0.10 between two runs of the same one. Shares, margins and gains are fractions: 0.05 is 5 points.
- `looks`: one entry when you look once (`"p": 0.05`). `plan` refuses limits that give too many false alarms together.
- `better` claims are corrected together (Holm). A `no worse` claim passes when the whole interval stays inside `margin`: the 95 % interval
  with one look, the interval at the look's level with several (98 % at p 0.02).
- `bad_margin` (optional, advised): the 95 % interval for more bad answers must end below it (95 % at every look: this limit is not
  made stricter for several looks). It needs `bad` and `bad_differ`, the share
  of items that are bad in one version and not in the other (0.10 when unknown).
- `seconds` (optional): machine seconds for one item, for the time estimate.

## grades.jsonl: one line for each item, version and judge

```json
{"item": "q17", "group": "document-3", "version": "new", "judge": "j1", "grade": "right"}
```

Add `"flag": true` when a program check contradicts the grade: it then counts as doubtful. The lines of the referee and
of a person (judge `person`) have the same form and are needed only for split or flagged grades; a person's grade ends the doubt. For a program-scored test use one judge, such as `"program"`.

## plants.jsonl: the planted answers

```json
{"item": "plant-04", "truth": "not good", "changed": "unit: bar -> kPa"}
```

`truth` is `good` or `not good`. Their grades have the same form as above, in a file of their own.

## How it computes

- Interval: cluster-robust, t on groups - 1. Each end is also at least as far out as the exact limit for rare events on its side (Clopper and
  Pearson): the lower end for the losses seen, the upper end for the wins seen; with no event that is 1 - 0.025^(1/items). Without it a loss as
  large as the margin passed as NO WORSE in 10 % of cases when few answers differed; with it 1 to 4 % (aim 2.5 %; simulated at 100 to 400 items).
  That limit takes the items of a group as unrelated. When hardly any answer differs and items of a group are alike, read the interval as
  wider: no difference in 160 items of 47 groups proves 2.3 %, 3.1 % with likeness 0.15, 7.5 % when the items of a group always agree.
- False BETTER or WORSE with planned looks: 3 to 4 %, simulated at 100 and 160 items for items that are unrelated. `plan` checks this for your
  looks. `plan` also simulates how often NO WORSE and the limit on bad answers pass when nothing changed, with the interval `read` uses.
- What p assumes: when nothing changed, a group is as likely to gain as to lose by the same amount. Many groups with a small gain against a few
  with a large loss break this (16 groups, nine in ten gaining 1 and one in ten losing 9: BETTER in 18 % of cases with no gain on average).
  Look at the groups' totals when the result rests on many small gains, and give the interval beside p.
- A look with fewer items graded than the design plans cannot show BETTER or NO WORSE: the missing ones may go the other way.
- With several `better` claims, a doubtful grade in one can change another through the joint correction: settle the doubts `read` asks about
  and read again before relying on any of them. `holds_in_worst_case` tries the two extremes and 200 random mixes, not every mix.
- `judges` fails a judge the design names when the file holds no plant graded by it.
- p: sign-flip test on the group totals, exact up to 200 differing groups. `plan` simulates it with the same exact p, once for groups whose items
  are unrelated and once for items much alike (0.15 of the spread belongs to the group).
- Grades that would undo a result: found by always taking the most harmful next one, so a slightly smaller set may exist.
- Few groups (under about 15), or one group with a quarter of the items or more, make the interval too narrow; `read` says so. p holds.
- p decides `better`; the interval may leave out zero while p does not pass. That is a hint, not a proof.

Sources: paired and clustered error bars for model tests, Miller 2024 (arXiv:2411.00640); planted-answer checks and rules
fixed in advance, `skills/bench/references/` here; planned looks after Pocock and O'Brien-Fleming, limits set by simulation.
