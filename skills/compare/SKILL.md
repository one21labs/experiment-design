---
name: compare
description: Use when planning, running or reading a test that compares versions of something - AI models, prompts, search or program settings, tools, methods - or when a claim such as "B is better", "no difference" or "just as good" rests on a score. Covers what to test and what to leave out, how many items, tuning against held-out sets, checking AI judges, stopping early, and what the numbers allow you to say. For the worth of a Claude Code skill use skill-test.
---

# Compare

A test is worth its time when its result changes what happens next. This is a process, not advice: the same steps in the same
order each time, so that a result can be trusted and the test repeated. Each step leaves something in `design.json`, and `plan` stays
NOT READY until the steps before a run are there. The script checks that a step was written down; doing it well is yours.

| Step | It leaves in the design |
|---|---|
| 1. Make the question clear, with the user | `goal`, `comparisons` |
| 2. Look for the answer before testing | `known` |
| 3. Choose the items, size the test, try 2 or 3 | `sets`, `looks`, `pilot` |
| 4. Is it worth its cost? Is it sound? Freeze | `usage`, `review`, a commit |
| 5. Run and judge | the grades, checked judges |
| 6. Read, report, file | the verdict in its own words |

Efficient means used well, not used least. Spend what settles the question; a test too small to settle it wastes all it spends, so
either pay for the right size or do not run it.

`C` below is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/compare.py"` (`python` where there is no `python3`, as on Windows; Python
3.9+, git, no packages, no model calls). File formats, with an example to copy: [files.md](references/files.md).

## 1. Make the question clear

- Say back in two or three sentences what is compared, which decision it serves, and which result would change that decision. Where you
  would have to guess one of these, or the smallest gain worth having, ask the user before planning further: a well-run test of the wrong
  question is wasted whole. Few questions, the one that changes the most first, each with what its answer changes. When the
  request already says it all, confirm it in one line and go on.
- `goal.confirmed` holds the user's own words, never yours. When nobody can be asked, write the assumption there with `goal.assumed`: true
  and plan on it. `plan` then stops before a paid run, and lets a free one go on with the assumption named.
- Write each decision as "if shown, we do X; if not, we do Y". Same action both ways: leave the comparison out.
- Is there a rule for choosing already, such as "a lead over 3 points wins"? Try it where nothing is better: `screen.py rule rule.json` says how
  often it then still picks something. With several options and few items that is often one time in four.
- Set, before any result: the smallest gain worth having, the largest loss you would accept, and how many more *bad* results
  (confident errors, crashes) are allowed. A new version can win on good answers and still be unacceptable.
- "Is it at least 90 % right?" has one version and a fixed mark: that is `mark.py` (step 3), not a comparison.
- "Is the cheap one good enough?" is a `no worse` claim with a margin. "No significant difference" never proves it.

## 2. Look for the answer first

- Search earlier results of your own, then published work. Write down where you looked, what it says and what is still open.
- The answer is there and fits your case: use it, and do not run the test. Part of it is there: test only the open part.

## 3. Choose the design and the items, size the test, try a few

**The design follows from the question; do not ask the user to pick one.** With one change it is a plain comparison. With two or
more changes, or two or more options for one thing, write what you know into `situation.json` and run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/screen.py" choose situation.json`: it sizes each design that fits and names the cheapest that can
settle the question. Tell the user the choice in one line, with its reason, its cost and the next best; they may overrule it. Choose before any
result is seen, and keep to it.

| In play | What it weighs |
|---|---|
| Several changes, "do we ship the lot?" | Everything on against today: one comparison |
| Several changes, "which ones matter?" | One at a time, or all together in opposite mixes (DoE), then a final test |
| Several options for one thing | All against today, or a small round that keeps the best, then a final test |
| Nothing fits the limit or the items | No test, and the smallest gain that could be proved; when answers cost nothing, what it can still be run for |
| One version, "does it reach the mark?" | `mark.py plan design.json`, then `read`: REACHES THE MARK, MISSES THE MARK or NOT SHOWN |

Testing changes together is cheaper when few of them help, and can cost more when most do; so give `helpful` when there is a reason to
expect one or the other. For the combined test, `screen.py sheet` deals the mixes and `screen.py read` says what each change does (HELPS, HURTS, NOT
SHOWN) and which to take forward. It only picks: the proof is the final test on new items, with `plan` and `read` as below. A change's
effect there is its average over the others, so two that need each other, or cancel each other, can mislead it.

- **What was used to choose or tune a version cannot also judge it.** Take the final test's items from other groups
  (documents, repos, customers), not only other questions from the same ones.
- Items that share a source are alike, and the script counts groups. Twenty documents with 2 questions each beat four with 10.
- More items beat repeated runs. Repeat a version only to learn how much chance alone changes: one full run, and a second and third on about
  a third of the items. Three full runs narrow the result far less than three times the items would. A repeat is not a version, so do not
  enter it as a change. Write beforehand which figure counts: run 1, or the mean of the runs.
- Whoever writes the items sees neither the versions nor their results. A second reader answers each item from the source
  before seeing the expected answer, and drops or repairs what is unclear.
- Include cases where the right behaviour is to decline, with a limit on made-up answers. None seen in
  6 still allows 39 % (95 % sure); none in 40, 7 %.
- One design has one set of items, one `groups` and one `differ`. When a second measure (a guard, say) runs on other items or changes far
  less often, give it a design of its own, freeze both before the run, and write which one decides.
- Write `design.json`, run `C plan design.json`. It shows the chance of proving a real gain, false alarms and machine time.
  It ends NOT READY while a `no worse` claim or a limit on bad answers would often fail a version that did all that was asked:
  do what it names. "Too small" means more groups or a larger effect, not a softer limit.
- **Pilot**: run 2 or 3 tuning items through every version and read the raw replies. A broken set-up shows here, and so does what an answer
  and a grade really cost.

## 4. Worth it, sound, frozen

- Write the measured tokens and a limit into `usage`: what the answer is worth to the user. `plan` prints the whole cost beside it. Over
  the limit: raise it with a reason, or do not run the test.
- A light test (up to 300,000 tokens and 10 minutes) needs one sentence for `goal` and for `known`, and the pilot is only advised.
- A large one (over 3,000,000 tokens or an hour), or a test of something you made: a separate reviewer gets the design and the
  question, not your view, and is asked how it could mislead, how your version could lose, and whether the search in step 2 was good
  enough. Correct the design, then note who, what they found and what changed in `review`.
- Commit the design, in the repository that will hold the grades, and commit the grades later, as the judges gave them. After
  the first grade is seen the design does not change; a change means new items. `read` checks the order in git and gives no
  result for a design it cannot show was fixed first.

**Get more from the same cost.** Go through these before a long run:
- Reuse answers and results that already exist and were made the same way.
- Drop comparisons whose likely outcome is "not proven" at any size you can afford (`plan` shows this for `no worse`).
- Plan two looks with stricter limits (p 0.02 at 100 items, then 0.042 at 160, costs 0 to 2 points of power). Keep the
  machine going while the first look is graded; stop it when that settles the matter. An unplanned look is not allowed:
  `read` takes a look only at its planned number of items.
- A first look that reads NOT FIRM does not settle the matter. Take the second look too and require both to pass,
  and write that down before any grade of the second look exists. It can only make a false pass rarer.
- Stop a side comparison for being hopeless whenever you like, but leave it in the design: a `better` claim that is taken out
  afterwards makes the correction for the others lighter, and one of them can then pass wrongly. Stopping it because
  it looks good can.
- Take times on a small quiet part; the rest of the items may run beside other work.
- Sort misses by cause from what was recorded, before running anything to find causes.

## 5. Run and judge

**Scored by a program, with no model answering or judging?** Then there are no tokens to limit and no judges to plant answers for: set
`usage` to `{"per_answer": 0, "free_because": "..."}` without a limit, name the judge `program`, and skip what is said here on usage
limits, packs, planted answers and referees. The goal, the search for the answer, the pilot, the size and the freeze stay.

While it runs, look at the usage limit before each batch: pause at 80 % of it, save each finished answer as it comes, and go on
after the reset with the ones that are missing, never from the start. Pin model, settings and data; check in the raw output that each
version really ran as described; when load or time of day could matter, let the versions take turns instead of running one after the other.

- Check by program wherever an answer can be checked by program. A judge only for the rest, the cheapest that passes the planted answers.
- One layout for all versions, neutral ids, shuffled. Strip whatever tells versions apart: notes, warnings, names.
- **Test the judge with planted answers in the same packs**: 24 real good ones and 24 with one thing changed (number, unit,
  at least/at most, a dropped condition, the neighbouring row). Give a changed one whose right grade is a bad grade the truth
  `bad`: a judge who calls wrong answers "partly" hides a rise in bad answers. `C judges design.json plants.jsonl
  plant-grades.jsonl` passes a judge with at most 3
  misses of each kind. Let someone outside the judges' model family check the good plants first: answers one family agreed on can be
  arguable, and then a strict judge fails for being right. If one fails, repair the instructions; do not draw judges until one passes.
  Instructions repaired against a set of plants have learned that set: plant new ones for the check that counts. The bar is
  coarse: a judge who misses 1 in 10 still passes in 6 of 10 tries. When grading in batches, put a share of the plants in each.
- Before using AI judges' grades, check in their records that the whole pack reached them and that they opened no other file.
  For a judge run through a command-line program: count the tokens it read and the items it graded (some programs cut a long prompt
  without a word: send smaller pieces), and switch off the user's own rules, skills and connections, which it may load and send along.
- Two judges, preferably of different model families and not the family being tested. A third (the referee) grades the splits;
  these still count as doubtful until a person settles them. The referee grades planted answers too: `read` gives no result
  while anyone who graded has not passed them.
- When the version itself gave no answer, grade it as not good; leaving it out flatters it. When the test equipment failed,
  run that item again. Settle which is which, in writing, before the grades are read.

## 6. Read, report, file

- `C read design.json grades.jsonl --look N --plants plants.jsonl plant-grades.jsonl` gives BETTER, WORSE, NO WORSE or
  NOT PROVEN, and where it applies a limit after it: NOT FIRM (doubtful grades could change it) or RESTS ON THE JUDGES (more
  undisputed grades would need checking than a person will). NOT FIRM comes first; the lines below it can add that the
  verdict also rests on the judges, and then the report says both. Report its words whole, the limit included: the first
  report made with this tool dropped the limit, and a reader took a judge-dependent result for a settled one.
- BETTER means more than nothing. Whether the gain reaches the smallest one worth having is read from the lower end of the
  interval: say which of the two the test showed.
- A design that is not frozen or judges that were not checked get no result. `--trial` shows the numbers marked TRIAL ONLY,
  for finding out what is wrong; a trial is not reported and nothing is done on it. A figure worked out by hand in place
  of a refused reading is no result either.
- A side measure that only had to be "no worse" is not shown to be better, however good its totals look: say "not worse".
- When versions differ in two things at once, the gain belongs to both together.
- Give the difference with its interval, not only the totals. "Not proven" is not "no difference": name what it could still be.
- NOT FIRM: do not take the design's action yet. A person settles the doubtful grades it lists, blind, a few at a time (on a
  blinded page where a tool for that is installed, such as a `blind-compare` skill; not as a list in chat): add
  each as a line with judge `person`, read again, and stop when the verdict holds. Add 5 grades drawn at random from the
  rest: picked cases say nothing about how often the judges are right.
- RESTS ON THE JUDGES: a fault both judges share (they saw the versions side by side; the plants were easy) leaves no
  doubtful grade. `read` says how few agreed grades would undo the result: report it in those words, or have a person
  check as many as it names.
- Groups of items or measures picked after seeing the grades are ideas for the next test, not results of this one.
- Then sort the misses by the step that caused them, by program where you can (was the source found? was it read? was it used?).
  The largest cause is the next thing to work on, on the tuning items.
- Say what the test cannot show: one kind of source, items written by a model, judges of one family.
- File the design, the grades and one line of result where step 2 of the next test will look.

## When someone brings a result that already exists

"B got 46 of 50, A got 41, so B is better" has no design to read. Ask four things, in this order, and answer from the
per-item results, not the totals:
- Were these the items B was tuned or chosen on? Then the score says B fits them, whatever the numbers.
- How many items changed, each way? 7 gained and 2 lost is the result; +10 points hides the 2.
- How many groups (documents, customers) do the items come from? Five manuals are five chances, not fifty.
- What would settle it: the version frozen, new items from other groups where there are any, and a size from `C plan`.
Say "not shown", not "no difference", and say what may be done meanwhile (a change that is cheap to take back can go in,
as long as nobody calls it verified).
