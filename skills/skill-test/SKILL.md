---
name: skill-test
description: Use when judging a finished Claude Code skill - is it worth its context or should it go, does it make answers better than no skill, is it followed the same way every time, does its description load it when it should and stay quiet when it should not - or when re-scoring skill benchmark results you already have. "Test this skill", "does this skill actually help", "should I keep this skill", "why doesn't my skill trigger". For writing or improving a skill use skill-creator; for comparing models, prompts or settings use compare.
---

# /skill-test

Judge a finished skill. A skill sets out a process to follow, so three things count: it loads when it should, it makes the work
better by more than chance, and its steps are followed every time and not now and then.

This is a process too: the same steps in the same order, each leaving something behind. The scripts do the arithmetic and refuse a
paid run whose steps are missing; you choose what to measure and say what the verdict means.

| Step | It leaves |
|---|---|
| 1. Make the question clear, with the user | `goal`, `if_keep`, `if_cut` in the design |
| 2. Look for the answer before testing | `known` |
| 3. Write the tasks, one expectation for each required step; pilot 2 or 3 | the eval file, `pilot` |
| 4. Is it worth its cost? Is it sound? | `usage`, `review`, a commit |
| 5. Run | the report |
| 6. Report and file | the verdict in its own words |

Efficient means used well, not used least: pay for a run that settles the question, or do not run it.

`python3` below is `python` where there is no `python3`, as on Windows (Python 3.9+). Everything here runs on Windows, macOS and Linux,
except `--substrate promptfoo`, which needs WSL on Windows.

The commands are written for Bash; on Windows, Git Bash takes them as they are. For Windows
PowerShell 5.1, put the command on one line, write the script's full path in place of
`${CLAUDE_PLUGIN_ROOT}/...`, and write each double quote inside a JSON argv as `\"`
(`--with-cmd '[\"C:/bin/claude.exe\", \"-p\"]'`): it strips the bare ones, and the JSON no longer parses.

## 1. Make the question clear

Say back which skill, which decision the test serves, and which result would change that decision. Ask the user about whatever you
would have to guess, before anything is run: a sound test of the wrong question is wasted whole. When the request already says it
all, confirm it in one line and go on. "Test my skill" does not say it: the skill's worth, its loading and its steps are three different
tests, and what the user would do with each result decides which one to run. Ask that in the same reply as anything else that is
missing, such as a path. Then pick what answers it:

| The question | Use |
|---|---|
| Is it worth its context? Is it followed every time? | [The benchmark](#the-benchmark-with-and-without-the-skill) |
| Does it load when it should? | [The loading test](#the-loading-test) |
| Would another judge agree with results we have? | [Re-judging](#re-judge-results-you-have) |

A skill that never loads is worth nothing whatever it says inside: when both are open, test the loading first, it is cheaper.

## 2. Look for the answer first

Earlier results for this skill, then published ones. Test only what is still open. Before testing a skill you wrote:
[evaluating-your-own-work.md](references/evaluating-your-own-work.md).

## The benchmark: with and without the skill

Each task is done with the skill and without it; both are graded against expectations written before the run.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bench_skill.py" --evals <evals.json> --design <design.json> \
  --with-cmd '<json argv, skill loaded>' --without-cmd '<json argv, bare>' \
  [--judge auto] [--substrate native|promptfoo] [--reps 3] [--practical <bar>] --yes
```

- **Without `--yes`** it prints the cost and what is still missing, and spends nothing. It also refuses before any
  spend when two evals share an id, or when an arm's or a check's program cannot be started.
- **The pilot** is a run of at most 3 tasks with `--reps 1`; it needs no design. Read its replies, and take the tokens for `usage` from it.
- **The design** has `question`, `if_keep`, `if_cut`, `goal`, `known`, `pilot`, `usage` and, for a large run, `review`. Fields and an example:
  [files.md](../compare/references/files.md). A light run (up to 300,000 tokens) needs one sentence for `goal` and for `known`.
- **Expectations.** Write one for each step the skill requires, so that `consistency` in the report can show which steps were met in
  every repeat, in some or in none. "Met in some" is a step the skill does not carry reliably: usually unclear wording, or a step that
  a script should enforce. It does not move the verdict; report it beside it. It needs `--reps` 2 or more.
- `--evals`: JSON list of `{id, task, expectations:[...]}`, or a skill folder's
  `evals/evals.json` as it is (skill-creator's schema). An expectation that can execute is
  `{text, check:[absolute argv]}`, graded by script, not the judge
  ([empirical-evals.md](references/empirical-evals.md#grading-reliability-with-a-same-family-judge-adr-0019)). Arms differ ONLY in skill loading (arm
  symmetry) — the task is appended as the final CLI arg. Arms run in an empty temp dir
  (with `native`, one per call), so every path in `--with-cmd`/`--without-cmd` must be absolute. Both arms still see your installed
  plugins, account-synced skills and CLAUDE.md unless locked down: a credentials-only
  `CLAUDE_CONFIG_DIR`, `--disable-slash-commands --strict-mcp-config` on both arms, and the skill
  injected in the with-arm via `--append-system-prompt-file` — or the result is a confounded null.
  A worked, run-verified argv pair: [substrate.md](references/substrate.md#locked-down-arms). A
  gap prints a warning and lands in the report as `arm_isolation_unverified`.
- An arm's reply must be UTF-8; one that is not becomes an excluded error cell, never a graded
  one, because its text cannot be read back as written. On Windows that means: give the arm's
  program as its `.exe`, or as `node <path to its .js>` (a `.cmd` or `.bat` file is refused
  before any spend, because cmd.exe would cut the task at its first line break), and set
  `PYTHONUTF8=1` for an arm that is a Python wrapper. Windows has no `/usr/bin/env`, so set
  `CLAUDE_CONFIG_DIR` in the shell before the command instead of as an `env` prefix in each
  arm; the lock-down check reads it from there.
- A check that ends in an uncaught Python exception is scored "not met" (exit 1) but named in the
  report under `checks_that_crashed`. Read those before the verdict: the check may be at fault,
  not the reply.
- `--substrate` selects the generation runner; see [substrate.md](references/substrate.md).
- `--reps` (default 3): generations per task x arm — a single pass cannot separate reliably-good
  from lucky (ADR 0058); use 1 only for the pilot.
- It does not pause at a usage limit by itself: look at the limit first, and do not start a run that would pass 80 % of it.

## The loading test

Does the description load the skill on the queries it should, and keep it out of the others?

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/trigger.py" --eval-set <set.json> --installed <name> \
  --model <full model name> --out <new folder> --yes [--runs 1] [--files <folder>]
```

- `set.json` is a list of `{"query": "...", "should_trigger": true|false}`. Near misses that should stay out teach the most.
- `--installed <name>` (`plugin:name` for a plugin's skill) tests it among all the user's other skills: what they really get.
  `--skill-path <folder>` tests a copy by itself, and compares descriptions:
  `--description as-written --description "<other text>"`.
- It is small, so it needs no design: say the number of sessions (printed without `--yes`) and what each outcome leads to.
- Protocol and what makes a rate valid: [description-ablation.md](references/description-ablation.md). Changing the description is
  skill-creator's work; test the changed one on queries it was not changed for.

## Re-judge results you have

Recompute a verdict from an already-graded, blinded benchmark dir, swapping only the judge. The only cost is judge calls
(`--cache` needs no CLI at all).

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bench_verdict.py" --dir <benchmark-dir> \
  --judge auto|<backend>|both [--cache <prior.jsonl>] [--cells-out <cells.jsonl>] \
  [--practical <bar>] [--out report.json]
```

- `--dir` must hold `graded/{verdicts.jsonl,keys.json}` and `arm_map.tsv` at the dir root, outside
  what the grader sees (`graded/arm_map.tsv` is still read for older dirs).
- `--judge auto` (default) resolves a backend per [judging.md](references/judging.md); `both` adds
  the judge-divergence diagnostic (agreement, kappa, verdict flip).
- Emits arm means, clustered C-B with 95% CI, KEEP/CUT, per-expectation, and `notional_cost_usd`.
  See [cost-and-verdict.md](references/cost-and-verdict.md).
- `--cells-out` also writes per-cell re-graded verdicts (jsonl, readable back as `--cache`) — the
  substrate for computing a pre-registered bar set on the second judge's basis so a
  judge-disagreement rule (disagree => bar NOT MET) is mechanical, never a manual comparison.

## Rules for every run

- A cross-family judge is the default because same-family grading (Claude grades Claude) is a
  measured confound; resolution order and wiring: [judging.md](references/judging.md).
- Cost is priced notionally at published rates even when marginally free.
- Small n (scenario-clustered): CIs are wide, verdicts are exploratory — a judge flip is a signal to
  re-measure, not a settled result. INCONCLUSIVE is not "no effect": say what it could still be.
- A run of more than 3,000,000 tokens, or a test of a skill you wrote: a separate reviewer sees the design first, without your view.
- Never edits a frozen dated benchmark dir (append-only, ADR 0041).
- **Design-time rules live one tier down — read them BEFORE a grid, not during.** Wording a
  pre-registration neutrally, arm output contracts and the ERROR-cell rule, and the saturation
  pre-screen: [pre-registration.md](references/pre-registration.md). What a verdict README may
  claim: [cost-and-verdict.md](references/cost-and-verdict.md).
- File the result where step 2 of the next test will look.

New benchmark dirs start from the canonical templates in `templates/` (grid runner, blinding,
grading workflow) — copy and adapt; never clone a sibling dated dir. The grading workflow needs
the Claude Code `Workflow` tool (#170 hard problem 3); without it, grade serially via `claude -p`.

Whole-skill protocol: [empirical-evals.md](references/empirical-evals.md).
