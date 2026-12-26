#!/usr/bin/env python3
"""Does a skill load when it should, and stay out when it should not? One `claude -p` session for each query and run.

  python trigger.py --eval-set set.json --skill-path DIR --model MODEL --out NEWDIR --yes      the skill by itself
  python trigger.py --eval-set set.json --installed NAME --model MODEL --out NEWDIR --yes      as installed, among your other skills

set.json is a list of {"query": "...", "should_trigger": true}. By itself: a copy with a name of its own in an empty project, without
your skills, settings and connections; --description TEXT tries another description, and given twice or more the descriptions
are tried in turns on the same queries ("as-written" is the one in SKILL.md). As installed is what a user really gets, and usually lower.

Loaded = the session called the skill or read its SKILL.md; the run is stopped there, so the skill's own work is not paid for. A run
that failed, timed out or did not list the skill exactly once says nothing (null) and is left out of the rate: it is never "did
not load". Sessions may read their own folder and load skills, nothing else. Runs on Windows, macOS and Linux.
Exit 0 all right, 1 a miss, 2 a run that says nothing, or a refusal.
"""
import argparse, json, os, re, shutil, signal, subprocess, sys, tempfile, threading, uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "lib"))
from spend_guard import add_spend_flag, require_yes  # noqa: E402

TOOLS = "Read,Glob,Grep,Skill,Agent"  # Agent is offered and refused: without it a prompt that asks for helpers cannot be obeyed
AS_WRITTEN = "as-written"
KEPT = ("assistant", "user", "result")  # other records of a stream describe the user's accounts and settings


def refuse(why):
    print(f"trigger: {why}", file=sys.stderr)
    sys.exit(2)


def read_set(path):
    form = 'It must be a list of {"query": "...", "should_trigger": true or false}, in UTF-8.'
    try:
        rows = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as e:
        refuse(f"the eval set {path} cannot be read ({e}). {form}")
    if not (isinstance(rows, list) and rows and all(isinstance(r, dict) and isinstance(r.get("query"), str) and r["query"].strip()
                                                    and isinstance(r.get("should_trigger"), bool) for r in rows)):
        refuse(f"the eval set {path} has the wrong form. {form}")
    return rows


def with_field(text, field, value):
    """SKILL.md with one field of its opening block replaced, a value over several lines included."""
    head = re.match(r"\ufeff?---\r?\n(.*?)^---[ \t]*\r?$", text, re.S | re.M)
    if not head:
        refuse("SKILL.md has no opening block between two lines of ---. Add one with name and description.")
    block, found = re.subn(rf"^{field}:.*\n(?:[ \t]+.*\n|[ \t]*\n)*", lambda m: f"{field}: {value}\n", head[1].replace("\r\n", "\n"), count=1, flags=re.M)
    if not found:
        refuse(f"SKILL.md has no {field} in its opening block. Add it.")
    return "---\n" + block + text[head.end(1):]


def plant(skill, work, description):
    """A copy of the skill in the project `work`, under a name nothing else has."""
    text = (skill / "SKILL.md").read_text(encoding="utf-8")
    name = f"{skill.name}-{uuid.uuid4().hex[:8]}"
    to = work / ".claude" / "skills" / name
    shutil.copytree(skill, to, ignore=shutil.ignore_patterns("evals", ".git"))
    text = with_field(text, "name", name)
    if description != AS_WRITTEN:
        text = with_field(text, "description", json.dumps(description, ensure_ascii=False))
    (to / "SKILL.md").write_bytes(text.encode("utf-8"))  # not write_text(newline=): Python 3.9 has no such option
    return name


def bare(name):
    return name.rsplit(":", 1)[-1]


def is_load(record, name):
    if record.get("type") != "assistant":
        return False
    for b in record.get("message", {}).get("content", []):
        if isinstance(b, dict) and b.get("type") == "tool_use":
            given = b.get("input") or {}
            if b.get("name") == "Skill" and str(given.get("skill", "")).lstrip("/") == name:
                return True
            if b.get("name") == "Read" and re.split(r"[\\/]+", str(given.get("file_path", "")))[-2:] == [bare(name), "SKILL.md"]:
                return True
    return False


def skills_called(records):
    return [b["input"].get("skill", "") for r in records if r.get("type") == "assistant" for b in r["message"]["content"]
            if b.get("type") == "tool_use" and b.get("name") == "Skill"]


def listing_fault(listed, name, original):
    if listed is None:
        return "the session printed no opening record"
    if listed.count(name) != 1:
        return f"{name} is not listed exactly once among the session's skills"
    twins = [s for s in listed if s != name and bare(s) in (bare(name), original)]
    return f"another copy of the skill is listed too: {', '.join(twins)}" if twins else ""


def stop(process):
    """The program and what it started."""
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True, check=False)
        else:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    process.wait()


def session(claude, query, work, name, original, a):
    """(loaded True, False or None; why it says nothing; the records). Read line by line, which works on a Windows pipe."""
    command = [*claude, "-p", "--model", a.model, "--tools", TOOLS, "--allowedTools", "Skill", "--permission-mode", "dontAsk", "--max-turns",
               str(a.max_turns), "--no-session-persistence", "--output-format", "stream-json", "--verbose"]
    if a.skill_path:
        command += ["--setting-sources", "project", "--strict-mcp-config"]
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE"}  # else a session started from a session refuses
    records, listed, late, loaded, last = [], None, threading.Event(), False, None
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as errors:
        given.write(query.encode("utf-8"))
        given.seek(0)
        p = subprocess.Popen(command, stdin=given, stdout=subprocess.PIPE, stderr=errors, cwd=work, env=env, start_new_session=os.name != "nt")
        clock = threading.Timer(a.timeout, lambda: (late.set(), stop(p)))
        clock.start()
        try:
            for line in p.stdout:
                try:
                    r = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if not isinstance(r, dict):
                    continue
                if r.get("type") == "system" and r.get("subtype") == "init":
                    listed = r.get("skills") or []
                    records.append({"type": "system", "subtype": "init", "model": r.get("model"), "skills": listed})
                elif r.get("type") in KEPT:
                    records.append(r)
                    last = r if r["type"] == "result" else last
                    if is_load(r, name):
                        loaded = True
                        break
            if loaded:
                stop(p)
            code = p.wait()
        finally:
            clock.cancel()
            stop(p)
            p.stdout.close()
        errors.seek(0)
        said = errors.read().decode("utf-8", "replace").strip()[-200:]
    fault = listing_fault(listed, name, original)
    if fault:
        return None, f"{fault}. {said}".strip(), records
    if loaded:
        return True, "", records
    if late.is_set():
        return None, f"no end after {a.timeout} s", records
    if last is None:
        return None, f"no result (exit code {code}): {said}", records
    if last.get("subtype") == "error_max_turns":
        return False, "", records
    if last.get("is_error") or code:
        return None, f"exit code {code}: {str(last.get('result'))[:200]} {said}".strip(), records
    return False, "", records


def one(job):
    claude, a, n, row, k, description, repeat = job
    work = Path(tempfile.mkdtemp(prefix="trigger-"))
    try:
        if a.files:
            shutil.copytree(a.files, work, dirs_exist_ok=True)
        name = plant(a.skill_path, work, description) if a.skill_path else a.installed
        loaded, why, records = session(claude, row["query"], work, name, a.skill_path.name if a.skill_path else bare(name), a)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    file = f"query-{n:02d}-description-{k + 1}-run-{repeat}.jsonl"
    (a.out / file).write_bytes("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records).encode("utf-8"))
    return {"query": row["query"], "should_trigger": row["should_trigger"], "description": k, "run": repeat, "loaded": loaded, "why": why,
            "skills_called": skills_called(records), "stream": file}


def per_query(rows):
    """The rate of each query and description over the runs that say something. Right: at least half load, or fewer than half do."""
    groups = {}
    for r in rows:
        groups.setdefault((r["description"], r["query"]), []).append(r)
    out = []
    for (k, query), runs in groups.items():
        counted, should = [r["loaded"] for r in runs if r["loaded"] is not None], runs[0]["should_trigger"]
        rate = sum(counted) / len(counted) if counted else None
        out.append({"description": k, "query": query, "should_trigger": should, "rate": rate, "loads": sum(counted), "counted": len(counted),
                    "null": len(runs) - len(counted), "passed": None if rate is None else (rate >= 0.5) == should})
    return out


def show(rows, queries, descriptions):
    for k, text in enumerate(descriptions):
        print(f"\ndescription {k + 1}: {text if text == AS_WRITTEN else text[:100]}")
        for q in (q for q in queries if q["description"] == k):
            mark = {True: "right  ", False: "MISS   ", None: "NOTHING"}[q["passed"]]
            instead = sorted({s for r in rows if (r["description"], r["query"]) == (k, q["query"]) for s in r["skills_called"]})
            print(f"  {mark} {'should load' if q['should_trigger'] else 'should stay out'}: loaded {q['loads']} of {q['counted']}: "
                  f"{' '.join(q['query'].split())[:90]}" + (f" (skills called: {', '.join(instead)})" if instead and not q["passed"] else ""))
        for should, what in ((True, "should load"), (False, "should stay out")):
            some = [r for r in rows if r["description"] == k and r["should_trigger"] is should and r["loaded"] is not None]
            if some:
                print(f"  {what}: {sum(r['loaded'] is should for r in some)} of {len(some)} runs right")
    for r in rows:
        if r["loaded"] is None:
            print(f"  says nothing: {r['stream']}: {r['why']}")


def options():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--eval-set", required=True)
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--skill-path", type=Path, help="folder with the SKILL.md: tested by itself")
    which.add_argument("--installed", metavar="NAME", help="name as sessions list it (plugin:name for a plugin's): tested as installed")
    ap.add_argument("--description", action="append", help="try this text instead (only with --skill-path); may be given more than once")
    ap.add_argument("--model", required=True, help="the full name: rates differ between models")
    ap.add_argument("--runs", type=int, default=1, help="for each query and description (default 1; repeat the queries that differ)")
    ap.add_argument("--files", type=Path, help="a folder copied into each session's own: a prompt about files that are not there tests something else")
    ap.add_argument("--out", type=Path, required=True, help="a new folder for the streams and summary.json")
    ap.add_argument("--at-once", type=int, default=1, help="sessions side by side (default 1: load on the computer causes timeouts)")
    ap.add_argument("--timeout", type=int, default=240, help="seconds for one session")
    ap.add_argument("--max-turns", type=int, default=6)
    add_spend_flag(ap, "paid sessions")
    return ap


def main(argv=None, claude=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    a = options().parse_args(argv)
    rows = read_set(a.eval_set)
    if a.description and not a.skill_path:
        refuse("--description needs --skill-path: an installed skill is tested with the description it has.")
    if a.skill_path:
        a.skill_path = a.skill_path.resolve()
        if not (a.skill_path / "SKILL.md").is_file():
            refuse(f"{a.skill_path} holds no SKILL.md. Give the skill's own folder.")
    if a.files and not a.files.is_dir():
        refuse(f"{a.files} is not a folder. Give the folder that holds the files the prompts speak of.")
    if min(a.runs, a.at_once, a.timeout, a.max_turns) < 1:
        refuse("--runs, --at-once, --timeout and --max-turns must be 1 or more.")
    if a.out.exists() and (not a.out.is_dir() or any(a.out.iterdir())):
        refuse(f"{a.out} is not empty. Name a new folder, so that no earlier result is overwritten.")
    if claude is None:
        found = shutil.which("claude")
        if not found:
            refuse("the program `claude` is not on PATH (the desktop app alone does not put it there). Install Claude Code's command-line "
                   "program, sign in, and run again.")
        claude = [found]
    descriptions = a.description or [AS_WRITTEN]
    total = len(rows) * a.runs * len(descriptions)
    each = f" x {len(descriptions)} descriptions" if len(descriptions) > 1 else ""
    require_yes(a.yes, f"{len(rows)} queries x {a.runs} runs{each} = {total} sessions on {a.model}, each stopped when the skill loads"
                + (". As installed, every session also carries your settings and connections" if a.installed else ""), out=sys.stderr)
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for repeat in range(1, a.runs + 1):
        for n, row in enumerate(rows, 1):
            turns = list(enumerate(descriptions))
            if (n + repeat) % 2:
                turns.reverse()  # taking turns in going first, so that no description gets the quieter machine
            jobs += [(claude, a, n, row, k, text, repeat) for k, text in turns]
    with ThreadPoolExecutor(a.at_once) as pool:
        runs = list(pool.map(one, jobs))
    queries = per_query(runs)
    (a.out / "summary.json").write_bytes((json.dumps({"model": a.model, "skill": a.installed or a.skill_path.name, "installed": bool(a.installed),
                                                    "descriptions": descriptions, "queries": queries, "runs": runs}, indent=1,
                                                   ensure_ascii=False) + "\n").encode("utf-8"))
    show(runs, queries, descriptions)
    if any(r["loaded"] is None for r in runs):
        print("\nNext: some runs say nothing. Mend the cause named above and run again in a new folder; do not read the rest as a result.")
        return 2
    if not all(q["passed"] for q in queries):
        print("\nNext: read the missed runs' streams first (did the prompt give the skill a job? were its files there?). Then change the "
              "description, and check it on queries it was not changed for.")
        return 1
    print("\nAll right. Compare rates only between runs of the same set, model and way of installing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
