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
  "seconds": {"old": 15, "new": 32, "new-small": 16},
  "goal": {"decision": "which search ships in the next release", "would_change": "a gain under 15 points, or more wrong answers",
           "confirmed": "yes: ship the new one only if it is clearly better, and the small model if it is as good"},
  "known": {"searched": ["our results of the last year", "published search tests"], "found": "better on web pages (+12 points)",
            "open": "whether that holds on scanned manuals"},
  "pilot": {"items": 3, "saw": "all nine replies complete; the new search cites the page"},
  "usage": {"per_answer": 3000, "per_grade": 1000, "limit": 3000000},
  "review": {"by": "a model of another maker, given the design only", "found": "too few scanned manuals", "changed": "47 manuals, not 20"}
}
```

`plan` calls this example NOT READY, on purpose: at 160 items D2 would be shown in only 61 % of cases when both models are truly
equal, and each limit on bad answers would fail an unchanged version about half the time. Section 4 of the skill says what to do then.

- `differ`: share of items that are good in one version and not in the other. Take it from an earlier test; 0.2 to 0.35 is common
  between versions, 0.05 to 0.10 between two runs of the same one. Shares, margins and gains are fractions: 0.05 is 5 points.
- `looks`: one entry when you look once (`"p": 0.05`). `plan` refuses limits that give too many false alarms together.
- `better` claims are corrected together (Holm). A `no worse` claim passes when the whole interval stays inside `margin`: the 95 % interval
  with one look, the interval at the look's level with several (98 % at p 0.02).
- `bad_margin` (optional, advised): the 95 % interval for more bad answers must end below it (95 % at every look: this limit is not
  made stricter for several looks). It needs `bad` and `bad_differ`, the share
  of items that are bad in one version and not in the other (0.10 when unknown).
- `bad_expected` (optional, in a comparison): the fall in bad answers you expect, below zero (`-0.05` for 5 points fewer). `plan` then
  shows how often the limit is met at that fall. Set it before the run, with your reason, never to make a plan pass.
- `seconds` (optional): machine seconds for one item, for the time estimate.

The steps before a run. `plan` ends NOT READY while one is missing; `read` does not ask for them, so older designs stay readable.

- `goal`: the `decision` the test serves, the result that `would_change` it, and the user's own words that `confirmed` it. When nobody could be
  asked: the assumption, with `assumed`: true. That stops a paid test until the user has spoken.
- `known`: where you `searched`, what you `found`, what is still `open`. Nothing open: use the answer, do not test.
- `pilot`: how many `items` were tried first (2 or more) and what you `saw` in the raw replies.
- `usage`: tokens `per_answer` and `per_grade`, input and output together, from the pilot's own records, and the `limit`. A 0 needs
  `free_because` ("a local model", "scored by program, no model"), and a test that costs nothing needs no `limit`. Answers are the items of the last look times the versions; grades are the answers and 48 planted ones
  times the judges that are models. Grades of a referee come on top.
- `review`: `by` whom, what they `found`, what was `changed`. Needed over 3,000,000 tokens or an hour.
- Light, up to 300,000 tokens and 10 minutes: `goal` and `known` may each be one sentence, and a missing `pilot` is only a reminder.

`skill-test` takes the same five fields in a design of its own, with `question`, `if_keep` and `if_cut` in place of the comparisons.

## Several changes or options: situation.json, and the design of a combined test

```json
{"changes": ["model", "prompt", "search"], "question": "which", "smallest_useful": 0.15, "differ": 0.30, "good_now": 0.60,
 "helpful": "few", "items_available": 400, "per_answer": 5000, "limit": 4000000}
```

- `changes`: 1 to 8 things that can each be on or off, or `options`: 2 to 20 replacements for one thing. `clash`: true when the changes cannot all be
  on together.
- `question`: "whether" (ship them all?) or "which" (find the ones that help).
- `smallest_useful` is the gain of one change worth having. `differ` and `good_now` (the share that is good today) are guessed when left out, and the
  answer says so. `helpful` ("few", "half", "most") only when there is a reason to expect it.

- `items_available` with `groups` (how many different sources they come from): the sizes then allow for items that are alike.
- `per_answer`: 0 when an answer costs nothing. A test that is too small is then named as such, with what it can still prove.

`screen.py rule rule.json` tries a rule of your own: `{"items": 204, "groups": 111, "differ": 0.14, "options": 3, "lead": 0.03, "smallest_useful": 0.05}`.

A combined test has a design of its own, for `screen.py sheet` and `read`: `question`, `grades`, `good`, `judges`, `sets`, `groups`, `differ` and
`smallest_useful` as above, `changes` (2 to 8), `items`, and the steps before a run (`goal`, `known`, `pilot`, `usage`, `review`). `sheet` adds the hash
of the run list to it; commit both. In its grades.jsonl the `version` is the mix as the sheet writes it: "101" is the first and third change on.

## One version against a mark: the design for mark.py

```json
{"question": "Is the assistant right on 90 % of text questions?", "version": "assistant", "mark": 0.90, "expected": 0.96, "items": 240, "groups": 60,
 "grades": ["right", "wrong"], "good": ["right"], "judges": ["program"], "if_reached": "ship it", "if_not": "work on the largest cause of misses",
 "sets": {"tuning": "tuning.jsonl", "held_out": "held-out.jsonl"}}
```

Add the steps before a run (`goal`, `known`, `pilot`, `usage`, `review`) as for any test. `expected` is how good the version is believed to be: a
version just above its mark needs very many items. The grades have the form below, with `version` as in the design.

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

`truth` is `good`, `not good` or `bad`. A `bad` plant must get one of the design's bad grades: a judge who calls a wrong answer
"partly" would hide a rise in bad answers. Their grades have the same form as above (item, judge, grade), in a file of their own.
Both files go to `judges`, and to `read` after `--plants`.

A judge passes when, of each kind, it misses at most one plant in 8 and never more than `plants_allowed` (in the design, 3 when
left out): good ones refused, faulty ones let through, bad ones called something milder. With 24 good and 24 faulty that is 3 of each.

## What `read` needs before it gives a result

- **A frozen design.** design.json is committed in git and unchanged since. The grades file is committed in the same repository, in
  a later commit than the design's last one. This shows the order of the commits, not what anyone had seen: it stops the honest
  slip, and a report still says when the design was written.
- **A planned look.** Exactly as many items are graded as the design gives for that look. Any other size is an unplanned look.
- **Checked judges.** Every judge with a grade in the file, the referee included, graded the planted answers and passed, on at
  least 12 good and 12 faulty ones (the skill asks for 24 of each). When the design limits bad answers, at least 12 of the
  faulty ones have the truth `bad`. The judges named `program` and `person` need none.
- Otherwise it prints what is missing and how to put it right, and stops (exit 2). With `--trial` it shows the numbers, marks every
  verdict TRIAL ONLY and ends with exit 1. Exit 0 means a result whose verdicts are all firm; exit 1 also when one is NOT FIRM.

## How it computes

- Interval: cluster-robust, t on groups - 1. Each end is also at least as far out as the exact limit for rare events on its side (Clopper and
  Pearson): the lower end for the losses seen, the upper end for the wins seen; with no event that is 1 - 0.025^(1/items). Without it a loss as
  large as the margin passed as NO WORSE in 10 % of cases when few answers differed; with it 1 to 4 % (aim 2.5 %; simulated at 100 to 400 items).
  In the no-event limit items that share a group count for less: as items / (1 + (items per group - 1) * 0.15). No difference in 160 items
  of 47 groups proves 3.1 % (2.3 % if all were unrelated; 7.5 % if the items of a group always agreed, which no data can rule out).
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
- Few groups (under about 15), or one group with a quarter of the items or more, make the interval too narrow; `read` says so.
- p decides `better`; the interval may leave out zero while p does not pass. That is a hint, not a proof.

Sources: paired and clustered error bars for model tests, Miller 2024 (arXiv:2411.00640); planted-answer checks and rules
fixed in advance, `skills/skill-test/references/` here; planned looks after Pocock and O'Brien-Fleming, limits set by simulation.
