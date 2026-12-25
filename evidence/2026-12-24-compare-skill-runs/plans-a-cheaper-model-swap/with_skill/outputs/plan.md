# Test plan: can Haiku replace Opus for ticket drafts?

## The answer up front

- **Tickets:** 320 new ones, one per customer, from customers *other than* your 12. Each is drafted by both models (640 drafts).
- **Switch if both are true:**
  1. Haiku is **no more than 10 points worse** on "sendable" drafts, allowing for chance.
  2. Haiku's **harmful** drafts are **no more than 5 points higher**, allowing for chance.
- **In practice**, out of 320 tickets (the exact line moves with how often the two models disagree):

| What you see | Passes if |
|---|---|
| Sendable drafts | Haiku has at most about 10 to 16 fewer than Opus (3 to 5 points) |
| Harmful drafts | Haiku has at most about 4 to 7 more than Opus (1 to 2 points) |

- **Lead's time:** about 4 to 6 hours with AI graders (estimate), against about 21 hours to grade all 640 drafts by hand.

Your 60 tickets cannot decide this. You tuned the prompt on them, so they flatter it, and 12 customers is too few.

## What the two limits mean (your call, before anything is graded)

I chose 10 and 5 points; you did not give me limits. "Just as good" cannot be proven exactly, only "not worse by more than X".

| If Haiku is truly... | Chance it passes the sendable limit |
|---|---|
| equal to Opus | about 95% |
| 5 points worse | about 40% |
| 10 points worse | under 3% |

- The harmful limit is a second hurdle: a Haiku with exactly as many harmful drafts as Opus clears it about 81% of the time. So a truly equal Haiku passes **both** roughly 8 times in 10.
- Tighter limits cost a lot. At 5 points sendable and 3 points harmful, even 776 tickets (two per customer) gives only about 75 to 80% on each. If 10 points is too loose for you, say so before the run.

## Grades

| Grade | Meaning | Counts as |
|---|---|---|
| send | Could go to the customer as is, or with a trivial touch-up | good |
| fix | Needs real editing, but would not mislead anyone | neither |
| harmful | Wrong fact, wrong policy, a promise you cannot keep, or another customer's details | bad |

No draft, an empty one or a refusal where an answer was possible counts as not good. A crash of the test script is rerun.

## Steps

**1. Get Haiku ready (on your 60 tickets).**
- Tune the prompt for Haiku as much as you like. Opus keeps today's prompt. The result then applies to "Haiku with its prompt", which is what you would ship.
- Pin the exact model versions and settings.
- Set up and test the graders first (step 4), then grade both models on the 60 with them. Record how often the two differ on "sendable" and on "harmful".
- **Stop here** if Haiku is 6 or more sendable drafts behind, or has 3 or more extra harmful ones. The final test would very likely fail.
- I assumed the models differ on 25% of tickets (sendable) and 10% (harmful). If you see more, rerun the plan check before freezing. At 35% and 15%, 320 tickets drops to about 83% and 63% on the two limits, so more tickets would be needed.

**2. Draw the 320 tickets.**
- From the helpdesk export, drop your 12 customers, then pick 320 customers at random and one ticket from each. Save the random seed.
- Write the exclusion rule first (spam, auto-replies, anything this prompt would never see) and apply it by script.
- Keep hard cases in, including ones where the right reply is "I can't do that" or "I'll escalate".
- If fewer than 320 customers have a usable ticket, take a second ticket from some and update `groups` in the design.
- Nobody tunes anything on these tickets or looks at the drafts before grading.

**3. Give the graders something to check against.**
- Use the reply your team actually sent, plus whatever policy or product facts the prompt gets. A draft need not match it word for word.
- The lead spot-checks 20 of those sent replies. If several are wrong or too thin, fix this before going on. Writing 320 fresh reference answers is the expensive fallback.

**4. Set up the AI graders and test them.**
- Two graders, preferably from two different non-Claude model families (both contenders are Claude), plus a third to settle splits. Check first that your data rules allow sending tickets to them. If only Claude is allowed, use it and say so in the report.
- Graders see drafts shuffled, with no model names or other giveaways.
- Hide 48 planted drafts among the real ones: 24 good, and 24 with one thing broken (a number, a condition, a policy, a promise). At least 12 of the broken ones must be plainly "harmful". The lead confirms the good ones are good.
- Each grader may miss at most 3 of each kind. If one fails, fix the grading instructions and regrade; do not swap graders until one passes.
- Also have the lead grade about 30 tuning tickets' drafts (60 drafts, about 2 hours) without seeing the AI grades. Where they disagree, fix the instructions. Use the step 1 drafts for this.

**5. Freeze.** Commit `design.json` to git before any of the 320 are graded. After that the limits and size do not change.

**6. Run and grade.** Generate all 640 drafts, check a few raw outputs to confirm each model really ran, grade, then commit the grades in a later commit. Check that each grader received every item.

**7. Read the result.**
```
python <compare skill>\scripts\compare.py judges design.json plants.jsonl plant-grades.jsonl
python <compare skill>\scripts\compare.py read design.json grades.jsonl --plants plants.jsonl plant-grades.jsonl
```

| Result | What you do |
|---|---|
| NO WORSE | Switch to Haiku |
| NO WORSE, but NOT FIRM | The lead grades the disputed drafts it lists, blind, plus 5 random others. Read again |
| NO WORSE, but RESTS ON THE JUDGES | Lead checks the number it asks for, or you accept and report it in those words |
| NOT PROVEN or WORSE | Stay on Opus. Sort Haiku's misses by cause; any retest needs new tickets |

"Not proven" does not mean Haiku is worse. It means this test could not rule out a loss bigger than you allowed.

## Lead's time (estimate)

| Task | Time |
|---|---|
| Grade 60 tuning drafts to calibrate the AI graders | 2 h |
| Spot-check sent replies and confirm the good plants | 1 to 2 h |
| Disputed or spot-check drafts after the run | 0 to 2 h |

This leaves out the time to write the grading instructions and build the planted drafts, which someone other than the lead can do.

## What this test will not show

- It judges drafts against your team's replies and an AI grader's reading, not against what customers think.
- A rare serious failure (say 1 in 200) can easily go unseen. Keep a person reviewing drafts after the switch.
- It holds for these model versions and this prompt. Rerun it when either changes.
- I have not priced the saving or the test. Check that the monthly saving is worth about a day of work between you and the lead before starting.

## Why one look, not two

Peeking at 200 tickets with stricter limits is possible, but a truly equal Haiku would clear the harmful limit there only about 60% of the time. With AI graders the extra 120 tickets are cheap, so read once at 320.
