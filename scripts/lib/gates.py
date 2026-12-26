"""The gates a test passes before it spends anything, shared by compare and skill-test.

Efficient means used well, not used least: a test may cost a lot when it settles its question, and should not run at all
when it cannot, when the answer is known, or when nobody has said what it is for. Pure functions over the design; the
fields and their meaning are in skills/compare/references/files.md. A field shows that a step was written down, not that it was
done well.
"""
import math
import re

LIGHT_TOKENS, LIGHT_MINUTES = 300_000, 10
LARGE_TOKENS, LARGE_MINUTES = 3_000_000, 60


def text(value):
    return isinstance(value, str) and bool(value.strip())


# A field that says it is empty. "Not unless it is better" or "I assume ..." are a user's words and stay.
HOLLOW = re.compile(r"\W*(assum(ption|ed)\b|placeholder|to ?do\b|tbd\b|nobody (was )?asked|not (yet )?(asked|confirmed)|not (yet )?run\W*$)", re.I)


def hollow(value):
    return isinstance(value, str) and bool(HOLLOW.match(value))


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def table(design, field):
    value = design.get(field)
    return value if isinstance(value, dict) else {}


def usage(design, answers, grades):
    """(tokens or None, what is wrong with the usage field or None)."""
    u, total, free = table(design, "usage"), 0, False
    for field, count in (("per_answer", answers), ("per_grade", grades)):
        if not count:
            continue
        if not number(u.get(field)):
            return None, f"usage.{field} is missing or no number. Take the tokens from the pilot's own records (input and output together)"
        total, free = total + count * u[field], free or u[field] == 0
    if free and not text(u.get("free_because")):
        return total, "a usage of 0 has no reason. Write usage.free_because, such as \"a local model\", or the real tokens"
    if total and not (number(u.get("limit")) and u["limit"] > 0):
        return total, f"no limit is set, and this test needs about {total:,.0f} tokens. Set usage.limit to what its answer is worth to you"
    if total and total > u["limit"]:
        return total, (f"it needs about {total:,.0f} tokens and the limit is {u['limit']:,.0f}. Raise usage.limit when the decision is worth "
                       "that, or do not run it: a test cut down until it cannot settle its question wastes all it spends")
    return total, None


def tier(tokens, minutes):
    """By cost, not by count. Unknown usage is never light."""
    if (tokens or 0) > LARGE_TOKENS or (minutes or 0) > LARGE_MINUTES:
        return "large"
    if tokens is not None and tokens <= LIGHT_TOKENS and (minutes or 0) <= LIGHT_MINUTES:
        return "light"
    return "medium"


def check(design, answers, grades, minutes=None):
    """answers: planned answers of all versions; grades: those a model must grade; minutes: machine time when known."""
    tokens, fault = usage(design, answers, grades)
    size, refused, notes = tier(tokens, minutes), [], []
    light = size == "light"

    def filled(field, parts):
        value = table(design, field)
        return all(text(value.get(p)) for p in parts) or (light and text(design.get(field)))

    if not filled("goal", ("decision", "would_change", "confirmed")):
        refused.append("Clear?: the goal is not settled, and a test of the wrong thing is wasted whatever it shows. Ask the user what is being "
                       "tested, which decision it serves and which result would change that decision; write goal.decision, "
                       "goal.would_change and, in the user's own words, goal.confirmed.")
    elif table(design, "goal").get("assumed") is True or hollow(table(design, "goal").get("confirmed")) or hollow(design.get("goal")):
        if tokens == 0:
            notes.append("The goal is an assumption. The test is free, so it may run; name the assumption in the report, and have the user "
                         "confirm the goal before anything is done on the result.")
        else:
            refused.append("Clear?: the goal is an assumption, and that stops before the paid run. Show the user the question, the decision and what would "
                           "change it; write their words in goal.confirmed and take goal.assumed out.")
    known = table(design, "known")
    searched = known.get("searched")
    places = text(searched) or (isinstance(searched, list) and bool(searched) and all(text(s) for s in searched))
    if not (places and text(known.get("found")) and text(known.get("open"))) and not (light and text(design.get("known"))):
        refused.append("Known?: look for the answer first, in earlier results and in published work. Write known.searched (the places), "
                       "known.found and known.open (what is still unanswered). When nothing is open, use the answer and do not run the test.")
    pilot = table(design, "pilot")
    items = pilot.get("items")
    if not (isinstance(items, int) and not isinstance(items, bool) and items >= 2 and text(pilot.get("saw"))
            and not hollow(pilot["saw"])):
        if light:
            notes.append("Run 2 or 3 items first and read the raw replies: a broken set-up shows there, before the rest is spent.")
        else:
            refused.append("Works?: no pilot. Run 2 or 3 items of every version, read the raw replies, and write pilot.items, pilot.saw and "
                           "the tokens each answer and grade took (usage).")
    if fault:
        refused.append(f"Worth it?: {fault}.")
    review = table(design, "review")
    if size == "large" and not all(text(review.get(p)) for p in ("by", "found", "changed")):
        refused.append("Sound?: this is a large test (over 3,000,000 tokens or an hour). Give a separate reviewer the question and the design, not "
                       "your view, and ask how it could mislead and whether the search behind `known` was good enough. Write review.by, "
                       "review.found and review.changed.")
    return {"refused": refused, "notes": notes, "tier": size, "tokens": tokens, "answers": answers, "grades": grades,
            "usage": table(design, "usage")}


def sum_line(r):
    """The estimate as a sum beside its limit, so that a wrong count or price can be seen."""
    if r["tokens"] is None:
        return f"Usage: {r['answers']} answers and {r['grades']} grades by a model; the tokens for each are not known yet."
    u = r["usage"]
    parts = [f"{n:,} {what} x {u[price]:,.0f}" for n, what, price in ((r["answers"], "answers", "per_answer"), (r["grades"], "grades", "per_grade")) if n]
    limit = f", limit {u['limit']:,.0f}" if number(u.get("limit")) else ""
    return f"Usage: {' + '.join(parts)} = about {r['tokens']:,.0f} tokens{limit}. A {r['tier']} test."
