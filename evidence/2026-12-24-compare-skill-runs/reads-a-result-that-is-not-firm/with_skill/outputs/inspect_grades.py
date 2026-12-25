"""Read-only breakdown of the grades: where the two judges split and what the referee said.
Usage: python inspect_grades.py <grades.jsonl>"""
import collections
import json
import sys

rows = [json.loads(line) for line in open(sys.argv[1], encoding="utf-8") if line.strip()]
cells = collections.defaultdict(dict)
for r in rows:
    cells[(r["item"], r["version"])][r["judge"]] = r["grade"]

print("fields:", sorted({k for r in rows for k in r}))
print("grade lines by judge:", dict(collections.Counter(r["judge"] for r in rows)))
split = {k: v for k, v in cells.items() if v.get("sonnet") != v.get("gpt")}
print("answers:", len(cells), "| sonnet/gpt differ:", len(split))
for version in ("old", "new"):
    s = [v for (i, ver), v in split.items() if ver == version]
    print(f"{version}: {len(s)} splits; referee said",
          dict(collections.Counter(v.get("grok", "(none)") for v in s)),
          "| split on good/not-good:", sum((v["sonnet"] == "right") != (v["gpt"] == "right") for v in s))
    for judge in ("sonnet", "gpt", "grok"):
        print(f"  {judge}:", dict(collections.Counter(v[judge] for (i, ver), v in cells.items() if ver == version and judge in v)))
