# Description Ablation — measuring whether a description triggers

Read this when testing whether a skill's DESCRIPTION activates Claude to load it — out of scope
for [empirical-evals.md](empirical-evals.md) (see its "Scope and limits").

## The two surfaces

Complementary, not alternatives — a single run cannot answer both:

| Surface | Loaded | Question | Instrument |
|---|---|---|---|
| description (frontmatter) | always, every session | Does it trigger? | this reference |
| body + references | on-demand, once triggered | Does the content earn its cost? | [empirical-evals.md](empirical-evals.md) |

A description that never triggers makes the body's content moot; a body that never earns its
cost makes triggering moot. Measure separately.

## The instrument

`scripts/trigger.py`. It asks two different questions, and the second is the one a user lives with:

- `--skill-path DIR`: the skill by itself, copied under a name of its own into an empty project, without your skills, settings and
  connections. For comparing descriptions: give `--description` twice or more (`as-written` is the one in SKILL.md).
- `--installed NAME`: as installed, among all your other skills. A description that always loads by itself can still lose to its
  neighbours here.

It replaced a runner taken over from Anthropic's skill-creator, which did not run on Windows.

## Validity: a rate belongs to its set-up

Compare rates only between runs of the same queries, model and way of installing; never quote one without them.

- **Neighbours.** Another installed copy of the skill takes its loads. The run then says nothing, and the script names the copy.
- **Load on the computer.** Sessions side by side slow each other into timeouts. One at a time is the default; each has a folder of its own.
- **Runs that say nothing.** A session that failed, timed out or did not list the skill once is left out of the rate, never counted as
  "did not load". A load seen counts whatever follows it.
- **The prompt must give the skill a job.** A query about files that are not there, or that asks for a tool that is not on offer, tests
  something else. `--files` puts files in each session's folder.

## Run protocol

1. Eval set: a flat JSON list, `{"query": str, "should_trigger": bool}`; not skill-creator's nested
   `should_fire`/`should_not_fire` form. Include near misses that should stay out.
2. Run:
   ```
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/trigger.py" --eval-set <path> --skill-path <skill-dir> --model <full model name> \
     --out <new folder> --yes [--description as-written --description "<other text>"]
   ```
   Without `--yes` it prints the number of sessions and stops. Descriptions take turns on each query, so that none gets the quieter machine.
3. Read the stream of every miss before changing a word. Change the description on some queries and check it on others.

## Verdict rule

Keep the SHORTEST description that holds the true-positive rate without raising the
false-positive rate — a longer description that buys no additional trigger accuracy is pure
context cost (the same "every char earns its place" bar as
[section-ablation.md](section-ablation.md)). Run 1 replicate per query first; escalate to 3
replicates ONLY for a query whose pass/fail flips between candidate descriptions. Escalated
looks are diagnostic (empirical-evals.md, Running the benchmark).

## Result snapshots

Keep the `--out` folder as it is, dated, under your repo's `benchmarks/<date>/`: `summary.json` holds the skill, the texts, the model
and each query's rate, and the streams show why. Append-only, per empirical-evals.md's Result snapshots.
