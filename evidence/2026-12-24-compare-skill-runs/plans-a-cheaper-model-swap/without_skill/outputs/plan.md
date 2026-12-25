# Test plan: can Haiku replace Opus for ticket drafts?

## The answer up front

| | |
|---|---|
| **Tickets** | **Plan for 300.** A 50-ticket first step sets the final number: 200, 300 or 350. All are new tickets, one per customer, none from your 12. |
| **Lead's time** | About 4 min a ticket (two drafts): **13 h, 20 h or 23 h.** |
| **Switch if** | Both: (1) Haiku loses no more tickets to Opus than the table below allows, and (2) Haiku has at most 3 more serious errors than Opus. |
| **What a pass means** | 95% confidence that Haiku's share of send-ready drafts is less than 5 points below Opus's. |

**The one choice for you: is "up to 5 points worse" acceptable?** That is up to 50 more drafts needing rework per 1,000 tickets. I assumed yes. If 10 points is acceptable, about 100 tickets (roughly 7 h) would do; if only 3, you would need about 700 when grades differ on 10% of tickets, more than your 400 customers can supply at one each. Decide this, and what counts as send-ready, before anyone grades.

## Before spending the lead's time

1. **Check the saving.** Run Haiku on the 60 and work out cost per ticket for both models from the token counts. Compare the monthly saving with 13 to 23 hours of the lead's time.
2. **Adapt the prompt for Haiku on the 60.** The prompt was tuned for Opus, so give Haiku a fair try. Change it as much as you like here.
3. **Freeze** both prompts, the exact model versions and all settings. No edits once test tickets are drawn.

Your 60 tickets are for tuning only. The prompt has been shaped around them and their 12 customers, so a score on them would flatter it and say little about the other 388.

## The test

**Draw the tickets**
- From the helpdesk export, take recent tickets (say the last 6 months) in random order. Keep the first ticket from each new customer and skip the 12 tuning customers, until you have 50; continue the same list later.
- Give the models only what was known when the first reply was due. No agent reply or later messages.
- Draw by script and record the random seed. Don't hand-pick or drop hard tickets; if one is unusable (spam, empty), apply the same written rule to all.

**Draft and grade**
- One draft per ticket from each model, produced as in real use.
- The lead sees the ticket once with both drafts beside it, left/right order random, model names hidden.
- Each draft gets two yes/no marks, judged on its own, not against the other:
  - **Send-ready:** I would send this with no change beyond a few words.
  - **Serious error:** wrong fact or policy, a promise we can't keep (refund, date, fix), another customer's information, or advice that could cause harm. A draft with one is never send-ready.
- No reference answers are needed for new tickets. The lead judges the draft directly.
- Grade in sessions of about an hour. Don't show the lead any running totals.

**Step 1: 50 tickets (about 3.5 h)**
- Stop if Haiku has lost a net 7 or more tickets, or has 3 or more serious errors that Opus did not. (If the two are truly equal, the net-loss stop fires by chance about 1% of the time.)
- Otherwise the number of tickets where the two grades differ sets the final size. Which model won is not used.

| Grades differ on | Final size | Lead's total time |
|---|---|---|
| 0 to 4 of 50 | 200 | 13 h |
| 5 or 6 | 300 | 20 h |
| 7 or more | 350 | 23 h |

**Step 2:** draw and grade the rest, then read the result once, at the final size. Don't add tickets afterwards because it came close; that makes a false pass much more likely.

## The pass mark

Only tickets where the two grades differ count. **Net loss** = (Opus send-ready, Haiku not) minus (Haiku send-ready, Opus not). Largest net loss that still passes:

| Tickets where they differ | 10 | 20 | 30 | 40 | 50 |
|---|---|---|---|---|---|
| 200 tickets | 2 | 2 | 0 | -2 | -2 |
| 300 tickets | 8 | 6 | 4 | 4 | 2 |
| 350 tickets | 10 | 8 | 6 | 6 | 4 |

A negative number means Haiku has to come out ahead. Example: 300 tickets, grades differ on 30, Opus wins 17 and Haiku 13: net loss 4, pass.

**Serious errors:** (Haiku-only) minus (Opus-only) must be 3 or less. Read every Haiku serious error whatever the count; if one is the kind you could not tolerate even once, don't switch.

## What this test can and cannot tell you

| If the truth is... | Chance of passing the quality rule (200 to 350 tickets) |
|---|---|
| Haiku equals Opus | 55% to 89% |
| Haiku is 2 points worse | 28% to 53% |
| Haiku is 5 points worse | about 5% (a wrong "switch") |
| Haiku is 10 points worse | under 0.5% |

- The two-step version as a whole (simulated, grades differing on 8% to 15%): an equal Haiku passes the quality rule 73% to 83% of the time, and one 5 points worse passes about 5%.
- **A fail does not prove Haiku is worse.** Even if the two are truly equal, the chance of passing both rules is only about two in three (assuming Opus makes a serious error on 2% of tickets). The test is built to avoid a wrong switch.
- **The serious-error rule is coarse.** At 300 tickets, if Opus errs 2% of the time and Haiku 4%, Haiku still gets through about 28% of the time; at 8%, almost never. Rare errors need the monitoring below.
- These figures assume grades differ on 10% to 15% of tickets. More disagreement means less chance of passing.
- Customers count equally here. If a few large customers send most of your tickets, check their results separately by eye.

## The AI grader

Don't let it decide this test: nobody has yet shown it agrees with your lead, and proving that takes hand grades anyway. It may also favour a particular model's style.

Do run it on the same drafts, hidden from the lead. It costs little, and afterwards you can see how many of the lead's serious errors and not-ready drafts it caught. If it catches nearly all the serious ones, use it to screen live Haiku drafts.

## After the result

- **Pass:** move about 10% of live tickets to Haiku for two weeks, then the rest. The lead grades 20 random drafts a week (about 40 min). Go back to Opus on 2 serious errors in a week, or if send-ready over four weeks (80 drafts) falls 10 points below the test figure. Retest when the model or prompt changes.
- **Fail:** sort the Haiku losses by cause. A prompt fix means a new test on unused tickets (the old test set becomes tuning material). If losses cluster in one ticket type, consider sending that type to Opus and testing that routing on fresh tickets.

## Running the numbers

`swap_test.py` holds the rule. Keep one row per ticket in a CSV with columns `ticket_id,customer_id,opus_pass,haiku_pass,opus_critical,haiku_critical` ("critical" = serious error).

```
python swap_test.py pilot grades.csv     # after 50: stop, or the final size
python swap_test.py decide grades.csv    # final verdict
python swap_test.py tables               # the figures behind this plan
```

It needs only Python. It does not draw tickets or call the models; that depends on your export format and drafting code.

## Assumptions to correct

5-point margin; 95% one-sided confidence; the 2 minutes is per draft; "about 400 customers" leaves at least 350 other than your 12 with a usable recent ticket; a single-reply draft is what is being judged.
