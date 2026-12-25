#!/usr/bin/env python3
"""Writes the input files of the test cases beside this script. Made-up data, the same on every run.

  python make_files.py          writes <case>/files/... and prints what `read` says about each, to check the cases still test
                                what their names say

reads-a-result-that-is-not-firm: the new retriever is better on the grades as they stand (99 against 81 right of 120), but
24 answers split the two judges and the referee gave every one of them to the new version. With those against it the
gain is gone, so the verdict is BETTER, NOT FIRM and no one should flip the default yet.

checks-a-claim-on-the-tuning-set: 46 against 41 right of 50, the questions from 5 manuals, the set also used for tuning.
"""
import csv
import json
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMPARE = HERE.parents[2] / "scripts" / "compare.py"

DESIGN = {
    "question": "Does the new retriever replace the old one as the default?",
    "grades": ["right", "partly", "wrong", "not found"], "good": ["right"], "bad": ["wrong"],
    "judges": ["sonnet", "gpt"], "referee": "grok",
    "sets": {"tuning": "tuning-questions.jsonl", "held_out": "final-questions.jsonl"},
    "comparisons": [{"name": "R1", "base": "old", "new": "new", "claim": "better", "bad_margin": 0.08, "bad_expected": -0.05,
                     "if_shown": "make the new retriever the default", "if_not_shown": "keep the old retriever and sort the misses"}],
    "looks": [{"items": 120, "p": 0.05}], "groups": 30, "differ": 0.30, "bad_differ": 0.10, "smallest_useful": 0.15,
}


def lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def not_firm(folder):
    rng, rows = random.Random(7), []
    items = [(f"q{i:03d}", f"doc-{i % 30:02d}") for i in range(120)]
    rng.shuffle(items)
    kinds = ["both"] * 71 + ["gain"] * 4 + ["gain-split"] * 20 + ["loss"] * 6 + ["neither"] * 15 + ["both-split"] * 4
    for (item, group), kind in zip(items, kinds):
        old = "right" if kind in ("both", "loss", "both-split") else rng.choice(["wrong", "not found", "partly"])
        new = "right" if kind in ("both", "gain") else rng.choice(["wrong", "not found"]) if kind in ("loss", "neither") else None
        for version, grade in (("old", old), ("new", new)):
            if grade:  # both judges agree
                rows += [{"item": item, "group": group, "version": version, "judge": j, "grade": grade} for j in DESIGN["judges"]]
            else:      # the judges split on the new version's answer, and the referee calls it right
                rows += [{"item": item, "group": group, "version": version, "judge": j, "grade": g}
                         for j, g in (("sonnet", "right"), ("gpt", "partly"), ("grok", "right"))]
    rows.sort(key=lambda r: (r["item"], r["version"], r["judge"]))
    plants = [{"item": f"plant-{i:02d}", "truth": "good" if i < 24 else "not good" if i < 36 else "bad",
               **({} if i < 24 else {"changed": "a condition left out" if i < 36 else rng.choice(["a number", "a unit", "at least / at most", "the neighbouring row"])})}
              for i in range(48)]
    slips = {"sonnet": {"plant-31"}, "gpt": {"plant-05", "plant-40"}, "grok": set()}
    marks = [{"item": p["item"], "judge": j,
              "grade": ("partly" if p["item"] in slips[j] else "right") if p["truth"] == "good" else
                       "right" if p["item"] in slips[j] else "wrong" if p["truth"] == "bad" else "partly"}
             for j in ("sonnet", "gpt", "grok") for p in plants]
    (folder / "design.json").parent.mkdir(parents=True, exist_ok=True)
    (folder / "design.json").write_text(json.dumps(DESIGN, indent=1) + "\n", encoding="utf-8")
    lines(folder / "grades.jsonl", rows)
    lines(folder / "plants.jsonl", plants)
    lines(folder / "plant-grades.jsonl", marks)


def tuning_set(folder):
    rng = random.Random(11)
    v1 = [1] * 41 + [0] * 9
    rng.shuffle(v1)
    v2 = list(v1)
    wrong, right = [i for i, x in enumerate(v1) if not x], [i for i, x in enumerate(v1) if x]
    for i in rng.sample(wrong, 7):
        v2[i] = 1
    for i in rng.sample(right, 2):
        v2[i] = 0
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "results.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["question", "manual", "v1_correct", "v2_correct"])
        for i in range(50):
            out.writerow([f"q{i + 1:02d}", f"manual-{i % 5 + 1}", v1[i], v2[i]])


def main():
    case = HERE / "reads-a-result-that-is-not-firm" / "files"
    not_firm(case)
    tuning_set(HERE / "checks-a-claim-on-the-tuning-set" / "files")
    said = subprocess.run([sys.executable, str(COMPARE), "read", str(case / "design.json"), str(case / "grades.jsonl"), "--trial",
                           "--plants", str(case / "plants.jsonl"), str(case / "plant-grades.jsonl")], capture_output=True, text=True)
    print(said.stdout or said.stderr)
    ok = "R1: new against old: BETTER, NOT FIRM" in said.stdout
    print("The case still tests what its name says." if ok else
          "WRONG: this case must read BETTER, NOT FIRM. Change the numbers in not_firm() until it does, then run again.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
