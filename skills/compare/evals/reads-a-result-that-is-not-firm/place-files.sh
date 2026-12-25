#!/usr/bin/env bash
set -eu
cp -R "$(dirname "$0")/files/." .
git init -q
git add design.json
git -c user.name=test -c user.email=test@example.com commit -q -m "design, fixed before grading"
git add grades.jsonl plants.jsonl plant-grades.jsonl
git -c user.name=test -c user.email=test@example.com commit -q -m "grades as the judges gave them"
