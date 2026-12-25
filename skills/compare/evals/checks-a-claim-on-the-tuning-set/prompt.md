---
tags: [skill-creator]
max_turns: 40
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

quick sanity check before I merge: prompt v2 got 46/50 on our eval set vs 41/50 for v1 (per-question results in results.csv, exact-match scored by script). That's +10 points so I'm calling v2 better and making it the default. The eval set is the 50 questions from our 5 product manuals that I've been iterating v2 against. Anything wrong with that? Put your answer in check.md.

Input files: results.csv
