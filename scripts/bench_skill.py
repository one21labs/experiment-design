#!/usr/bin/env python3
"""bench_skill.py — paired with/without value benchmark for a skill, cross-family judged (ADR 0055).

Generate each eval task under two arms (skill-loaded vs bare) via the rented substrate, grade each
output against pre-registered expectations with the cross-family judge, and report the with-without
fraction-met delta + KEEP/CUT verdict (ADR 0025 shape). Reuses benchstats for the math.

Eval file: JSON list of {"id","task","expectations":[...]}, or a skill folder's evals/evals.json
in skill-creator's schema (load_evals). An expectation is a string the judge
grades, or {"text", "check": [argv...]} that a script grades instead (lib/script_check.py). Arms: {"with":[argv...],"without":[argv...]}
where the task text is appended as the final CLI arg. Substrate + judge are injected so the
orchestration core (grade_all/aggregate) is unit-testable offline (see bench_skill_test.py).

Prints a cost estimate and refuses to spend without --yes (the refusal ADR 0016 made the
condition for /skill-test being model-invocable at all).
"""
import argparse, functools, json, ntpath, os, re, shutil, sys, tempfile
from collections import defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "lib"))
import rubric, benchstats, gates  # noqa: E402
from judge import make_judge, met_map, JudgeError, BACKENDS  # noqa: E402
from substrate import make_substrate  # noqa: E402
from spend_guard import add_spend_flag, require_yes  # noqa: E402
from bench_io import report_json  # noqa: E402
from script_check import CheckError, check_of, text_of, run_check  # noqa: E402
from hermetic_driver import instructions_above  # noqa: E402


def grade_all(gen_rows, evals_by_id, judge, run_check=run_check):
    """gen_rows: [{prompt_id, arm, output[, error]}] -> (cells: [{bid, arm, scenario, met}], errors).
    Expectations with a "check" are graded by their script, run first; the judge sees only the
    rest, renumbered 1..k, and is not called when there are none. A generation that failed (row
    carries "error") or a cell its judge or a check cannot grade is recorded in errors and
    EXCLUDED, never graded: scoring it would charge a CLI, judge, or check failure to the arm, and
    one bad call must not end the run."""
    cells, errs = [], []
    for r in gen_rows:
        ev = evals_by_id[r["prompt_id"]]
        exps = ev["expectations"]
        bid = f'{ev["id"]}:{r["arm"]}:r{r.get("rep", 1)}'
        if r.get("error"):
            errs.append({"bid": bid, "error": "generation: " + r["error"][:200]})
            continue
        judged = [i for i, e in enumerate(exps, 1) if not check_of(e)]
        try:
            met = {i: run_check(check_of(e), r["output"])
                   for i, e in enumerate(exps, 1) if check_of(e)}
            if judged:
                m = met_map(judge.grade(rubric.skill_grade_prompt(
                    ev["task"], r["output"], [text_of(exps[i - 1]) for i in judged]),
                    rubric.GRADE_SCHEMA), len(judged))  # strict met_map: exactly ids 1..k
                met.update({i: m[k] for k, i in enumerate(judged, 1)})
        except (JudgeError, CheckError) as e:  # parse_reply makes a non-JSON reply a JudgeError
            errs.append({"bid": bid, "error": str(e)[:200]})
            continue
        met = {i: met[i] for i in range(1, len(exps) + 1)}
        cells.append({"bid": bid, "arm": r["arm"], "scenario": str(ev["id"]), "met": met})
    return cells, errs


PATH_FLAG = re.compile(r"(dir|file|path|settings|config)$")
# A flag whose value is always a path it reads, so a relative one is wrong whether or not it exists
# here. Not `settings` or `config` (inline JSON; --strict-mcp-config takes no value), and not a
# flag that names an output, which belongs in the program's own directory.
READS_PATH_FLAG = re.compile(r"^(?!.*out).*[-_](dir|file|path)$")
FILE_EXT = re.compile(r"\.[A-Za-z]\w*$")  # cfg.json, notes.md; not a version like 4.5
# What separates directories on this system: "/" alone on Linux and macOS, where a backslash is
# an ordinary filename character; "\" and "/" on Windows (`.\arm.cmd`, `tools\arm.exe`).
PATH_SEPS = tuple(s for s in (os.sep, os.altsep) if s)


def has_sep(s):
    return any(sep in s for sep in PATH_SEPS)


def anchored(p):
    """Does `p` name the same place from every working directory? On Windows that takes a drive (or
    a \\\\server\\share) and a root: os.path.isabs also accepted `\\cfg.json`, which depends on the
    current drive, up to Python 3.12."""
    if os.sep != "\\":
        return os.path.isabs(p)
    drive, rest = os.path.splitdrive(p)
    return bool(drive) and (rest.startswith(PATH_SEPS) or drive.startswith(("\\\\", "//")))


def relative_path_args(argv):
    """The args of an arm argv that only resolve from the caller's cwd. Arms run from an empty
    temp dir (NativeSubstrate), where these silently miss (the skill not loaded) or fail to
    launch. argv[0] resolves through PATH, so only a path separator (PATH_SEPS) makes it
    cwd-relative. A later arg, or the value of `--flag=value`, counts when it exists here and
    looks like a path: it has a separator, starts with `.`, ends in a file extension
    (`-c cfg.json`), or follows a flag named like a path (`--plugin-dir myplug`); a plain option
    value such as `--model sonnet` never does. After a flag that always reads a path
    (READS_PATH_FLAG) it counts even when nothing is there. On Windows `C:skills` and `\\skills`
    are relative too."""
    out = []
    for i, a in enumerate(argv):
        if i == 0:
            # `C:arm.cmd` (Windows: a drive letter and no root) has no separator, yet resolves
            # against that drive's current directory. splitdrive is always empty elsewhere.
            if (has_sep(a) or os.path.splitdrive(a)[0]) and not anchored(a):
                out.append(a)
            continue
        flag, val = (a.split("=", 1) if a.startswith("-") and "=" in a else (argv[i - 1], a))
        if not val or anchored(val):
            continue
        pathlike = (has_sep(val) or val.startswith(".") or FILE_EXT.search(val)
                    or os.path.splitdrive(val)[0] or PATH_FLAG.search(flag.lstrip("-")))
        always = (READS_PATH_FLAG.search(flag) and flag.startswith("-")
                  and not val.startswith(("-", "{") + PATH_SEPS))
        if always or (pathlike and os.path.exists(val)):
            out.append(a)
    return out


def unsendable(s):
    """Why no program can be handed the text `s` as an argument, or None."""
    if "\0" in s:
        return f"a NUL character (at {s.index(chr(0))}), which no command line can carry"
    try:
        s.encode("utf-8")
    except UnicodeEncodeError as e:
        return f"half of a character pair (at {e.start}), which has no UTF-8 form"
    return None


def load_evals(path):
    """The eval list from either accepted file shape: a bare list of {"id","task","expectations"},
    or skill-creator's schema, {"skill_name","evals":[{"id","prompt","expectations"}]} — the
    evals/evals.json a skill folder carries, where "prompt" is the task. Exits naming the eval on
    a shape this runner cannot measure, before any spend."""
    # UTF-8 on every system, never the platform encoding (cp1252 on Windows garbles a non-ASCII
    # task with no error); "-sig" also accepts the byte-order mark Windows PowerShell writes.
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    evals = data.get("evals") if isinstance(data, dict) else data
    if not isinstance(evals, list) or not evals:
        sys.exit(f"--evals {path}: expected a non-empty list of evals, or an object with an "
                 f"'evals' list (skill-creator's schema)")
    out, seen = [], {}
    for n, e in enumerate(evals, 1):
        task = (e.get("task") or e.get("prompt")) if isinstance(e, dict) else None
        if not task or "id" not in e or not e.get("expectations"):
            sys.exit(f"--evals {path}: eval #{n} needs 'id', 'task' (or 'prompt') and a non-empty "
                     f"'expectations' list")
        if e.get("files"):  # arms run from an empty temp dir; measuring without them is a lie
            sys.exit(f"--evals {path}: eval {e['id']} lists input 'files', which this runner does "
                     f"not stage — inline them in the task text")
        # as text: ids name the scenarios of the report, where 7 and "7" are one
        if seen.setdefault(str(e["id"]), n) != n:
            sys.exit(f"--evals {path}: eval #{n} has id {e['id']}, and so has eval "
                     f"#{seen[str(e['id'])]}: the replies to one would be graded against the "
                     f"other's expectations. Give each eval its own id")
        bad = unsendable(task) if isinstance(task, str) else "no text"
        if bad:
            sys.exit(f"--evals {path}: the task of eval {e['id']} holds {bad}. Fix it in the file")
        out.append({**e, "task": task})
    return out


ENV_FLAGS_TAKING_A_VALUE = ("-u", "--unset", "-C", "--chdir")


def split_env(argv, environ):
    """(the program an argv launches or None, the environment it gets): argv[0] and `environ`, or
    what an `env` prefix of flags (`-i`, `-u NAME`) and `K=V` assignments makes of them."""
    i, env = 0, dict(environ)
    if argv and os.path.basename(argv[0]) == "env":
        i = 1
        while i < len(argv):
            a = argv[i]
            if a in ENV_FLAGS_TAKING_A_VALUE:
                if a in ("-u", "--unset") and i + 1 < len(argv):
                    env.pop(argv[i + 1], None)
                i += 1
            elif a in ("-", "-i", "--ignore-environment"):
                env = {}
            elif a.startswith("--unset="):
                env.pop(a.split("=", 1)[1], None)
            elif not a.startswith("-"):
                if "=" not in a:
                    break
                k, v = a.split("=", 1)
                env[k] = v
            i += 1
    return (argv[i] if i < len(argv) else None), env


def program_of(argv):
    """The program an arm argv launches: argv[0], or the first word after an `env` prefix."""
    return split_env(argv, {})[0]


BATCH_EXTS = (".cmd", ".bat")  # what an npm-installed CLI's shim is on Windows


def launch_problem(prog, which=shutil.which, platform=sys.platform, gets_task=True):
    """Why the program `prog` cannot be started as an arm (or, with gets_task False, as a check,
    which is handed no task in its arguments), or None. Windows starts .exe and .com files: by bare
    name only an .exe (CreateProcess appends nothing else, whatever PATHEXT and shutil.which
    say), and a batch file by full path through cmd.exe, which corrupts the task with no error.
    A .ps1, .js or .vbs needs its interpreter named."""
    found = which(prog) if prog else None
    if found is None:
        return f"{prog or 'no program'} is not installed, not executable, or not on PATH"
    if platform != "win32":
        return None
    bare = "." not in ntpath.basename(prog)
    if bare and which(prog + ".exe"):
        return None
    ext = ntpath.splitext(found)[1].lower()
    if ext in BATCH_EXTS and (gets_task or bare):
        return (f"{prog} resolves to {found}, a batch file. Windows "
                f"runs a .cmd or .bat through cmd.exe, which cuts the prompt at its first "
                f"newline and expands %NAME%, so the arm would answer a corrupted task "
                f"with no error. Give the absolute path of the program's .exe, or "
                f"`node <path to its .js>` (open the batch file to see which script it "
                f"starts)") if gets_task else (
                f"{prog} resolves to {found}, a batch file, which Windows does not start by its "
                f"bare name. Give its absolute path")
    if ext not in BATCH_EXTS and (ext != ".exe" if bare else ext not in (".exe", ".com")):
        return (f"{prog} resolves to {found}, which Windows cannot start directly: only a program "
                f"file can be. Give the absolute path of an .exe, and for a script the program "
                f"that runs it first, such as [\"node\", \"<path>.js\"] or [\"powershell\", "
                f"\"-File\", \"<path>.ps1\"]")
    return None


def missing_programs(arms, which=shutil.which, platform=sys.platform):
    """Arm programs that cannot be started, as refusal lines. Without this check every cell fails
    to launch and the run ends NO-DATA with exit 0, which reads as a result."""
    out = []
    for arm in arms:
        why = launch_problem(program_of(arm["cmd"]), which, platform)
        if why:
            out.append(f"--{arm['name']}-cmd: {why}" + (
                "" if "resolves to" in why else
                ". The Claude desktop app alone does not put `claude` on PATH — "
                "install the CLI (https://code.claude.com/docs/en/setup) or give the "
                "program's absolute path"))
    return out


LOCKDOWN_FLAGS = ("--disable-slash-commands", "--strict-mcp-config")
USER_CONTEXT_FILES = ("settings.json", "CLAUDE.md")


def config_dir_of(argv, environ=os.environ):
    """The CLAUDE_CONFIG_DIR an arm runs under: what an `env` prefix in its argv sets or removes,
    else the caller's (substrate.arm_env)."""
    return split_env(argv, environ)[1].get("CLAUDE_CONFIG_DIR")


def lockdown_gaps(arms, environ=os.environ):
    """Why the arms may not be isolated from the caller's own setup; [] when they match the
    SKILL.md recipe. A credentials-only CLAUDE_CONFIG_DIR alone is not enough: the CLI syncs
    account plugins and skills into it on first use, so each arm also needs LOCKDOWN_FLAGS.
    Checks the recipe, not the outcome — a warning, never a refusal (one21labs/experiment-design#1)."""
    gaps = []
    for arm in arms:
        missing = [f for f in LOCKDOWN_FLAGS if f not in arm["cmd"]]
        if missing:
            gaps.append(f"{arm['name']} arm lacks {' '.join(missing)}")
    dirs = {arm["name"]: config_dir_of(arm["cmd"], environ) for arm in arms}
    if None in dirs.values():
        gaps.append("CLAUDE_CONFIG_DIR unset for an arm: it reads your own ~/.claude")
    elif len(set(dirs.values())) > 1:
        gaps.append(f"arms use different CLAUDE_CONFIG_DIRs: {dirs}")
    else:
        d = next(iter(dirs.values()))
        found = [f for f in USER_CONTEXT_FILES if os.path.exists(os.path.join(d, f))]
        if found:
            gaps.append(f"CLAUDE_CONFIG_DIR {d} holds {found}, which every arm loads")
    return gaps


def aggregate(cells, with_arm="with", without_arm="without", practical=0.0):
    delta = benchstats.clustered_delta(cells, with_arm, without_arm)
    # matched-scenario, scenario-weighted: these subtract to the verdict's mean
    return {"arm_means": {a: round(v, 3) for a, v in delta["arm_means"].items()},
            "with_minus_without": benchstats.keep_verdict(delta, practical),
            "per_scenario": {k: round(v, 3) for k, v in delta["per_scenario"].items()}}


def consistency(cells, evals_by_id):
    """For each arm: how many steps (one expectation of one task) were met in every repeat, in some, in none. A skill describes a
    process to follow, and an average hides a step that is followed only now and then. Reported beside the verdict, never part of
    it. A step graded in fewer than two repeats says nothing about this and is counted apart."""
    seen = defaultdict(list)
    for c in cells:
        for i, met in c["met"].items():
            seen[c["arm"], c["scenario"], i].append(bool(met))
    out = {}
    for (arm, task, i), met in seen.items():
        r = out.setdefault(arm, {"every": 0, "some": 0, "none": 0, "not_repeated": 0, "varied": []})
        if len(met) < 2:
            r["not_repeated"] += 1
        elif all(met) or not any(met):
            r["every" if met[0] else "none"] += 1
        else:
            r["some"] += 1
            r["varied"].append({"task": task, "step": text_of(evals_by_id[task]["expectations"][i - 1]), "met": f"{sum(met)} of {len(met)}"})
    return out


PILOT_TASKS = 3


def open_gates(path, tasks, reps, answers, grades):
    """What still has to be done before this run, as lines to print; empty when it may start. The pilot itself needs no design."""
    if path is None:
        if tasks <= PILOT_TASKS and reps == 1:
            return []
        return [f"no design. Run a pilot first (at most {PILOT_TASKS} tasks with --reps 1 needs none), then write a design and pass it with "
                "--design design.json (fields: skills/compare/references/files.md, with if_keep and if_cut)."]
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        return [f"{path} cannot be read as JSON in UTF-8 ({e}). Correct the file and run again."]
    if not isinstance(d, dict):
        return [f"{path} is not a JSON object. Start from the example in skills/compare/references/files.md."]
    r, lines = gates.check(d, answers, grades), []
    if not (gates.text(d.get("if_keep")) and gates.text(d.get("if_cut"))):
        lines.append("if_keep and if_cut are missing. Write what will be done after each verdict, before the run.")
    elif d["if_keep"].strip() == d["if_cut"].strip():
        lines.append(f"both verdicts lead to the same action ({d['if_keep']}), so the run is not worth its cost. Do not run it.")
    print(gates.sum_line(r), file=sys.stderr)
    for note in r["notes"]:
        print("NOTE: " + note, file=sys.stderr)
    return lines + r["refused"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--evals", required=True, help="JSON list of {id, task, expectations[]}, or a skill's evals/evals.json "
                         "(skill-creator schema)")
    arm_note = ("; arms run from an empty temp dir, so every path in it must be absolute")
    ap.add_argument("--with-cmd", required=True,
                    help="argv (JSON list) for the skill-loaded arm" + arm_note)
    ap.add_argument("--without-cmd", required=True, help="argv (JSON list) for the bare arm" + arm_note)
    # Derived from judge.BACKENDS, never restated — see the same note in bench_verdict.py.
    ap.add_argument("--judge", choices=["auto", *sorted(BACKENDS)], default="auto",
                    help="auto = the first reachable backend in judge.AUTO_ORDER, preferring "
                         "cross-family")
    ap.add_argument("--substrate", choices=["native", "promptfoo"], default="native")
    ap.add_argument("--reps", type=int, default=3,
                    help="generations per task x arm (a single pass cannot separate reliably-good "
                         "from lucky; ADR 0019/0058 — set 1 only for a smoke run)")
    ap.add_argument("--practical", type=float, default=0.0,
                    help="pre-registered minimum difference worth having; KEEP needs the CI's "
                         "lower bound above it (benchstats.keep_verdict)")
    ap.add_argument("--design", help="the design (JSON): what the test is for, what is known, the pilot, the usage limit. Needed for a "
                         f"paid run of more than {PILOT_TASKS} tasks or more than one repeat")
    ap.add_argument("--out", default="-")
    add_spend_flag(ap, "paid generation")
    a = ap.parse_args()
    if a.reps < 1:
        sys.exit("--reps must be >= 1")

    evals = load_evals(a.evals)
    evals_by_id = {e["id"]: e for e in evals}
    arms = [{"name": "with", "cmd": json.loads(a.with_cmd)},
            {"name": "without", "cmd": json.loads(a.without_cmd)}]
    for arm in arms:
        rel = relative_path_args(arm["cmd"])
        if rel:
            sys.exit(f"--{arm['name']}-cmd: {rel} are relative paths; arms run from an empty temp "
                     f"dir, where they would not resolve — make them absolute (on Windows, from "
                     f"the drive letter)")
        bad = [b for b in map(unsendable, arm["cmd"]) if b]
        if bad:
            sys.exit(f"--{arm['name']}-cmd: an argument holds {bad[0]}. Take it out")
    for ev in evals:  # checks also run from an empty temp dir; refuse before any spend
        for e in ev["expectations"]:
            c = check_of(e)
            if isinstance(e, dict) and "check" in e and not (
                    isinstance(c, list) and c and all(isinstance(x, str) for x in c)):
                sys.exit(f"eval {ev['id']}: a check must be a non-empty argv list of strings")
            if c and relative_path_args(c):
                sys.exit(f"eval {ev['id']}: check {relative_path_args(c)} are relative paths; "
                         f"checks run from an empty temp dir — make them absolute")
            why = c and (next(("an argument holds " + b for b in map(unsendable, c) if b), None)
                         or launch_problem(c[0], gets_task=False))
            if why:
                sys.exit(f"eval {ev['id']}: this check cannot be run: {why}. Every cell it grades "
                         f"would be lost after its generation was paid for")
    missing = missing_programs(arms)
    if missing:
        sys.exit("\n".join(missing))
    if a.substrate == "promptfoo" and sys.platform == "win32":
        sys.exit("--substrate promptfoo starts each arm through a bash script, which native Windows "
                 "does not run. Use --substrate native (the default), or run the command in WSL")
    above = instructions_above(tempfile.gettempdir())
    if above:
        sys.exit(f"arms run in the temp dir {tempfile.gettempdir()}, which is below {above}: every "
                 f"arm would load it, the bare one too. Set TMPDIR (TEMP on Windows) to a folder "
                 f"with no CLAUDE.md above it")
    n_judged = sum(any(not check_of(e) for e in ev["expectations"]) for ev in evals)
    gaps = lockdown_gaps(arms)
    for g in gaps:  # before the spend prompt, so a dry run shows it
        print("WARNING: arms not locked down — " + g, file=sys.stderr)
    n_gen = len(evals) * 2 * a.reps
    waiting = open_gates(a.design, len(evals), a.reps, n_gen, n_judged * 2 * a.reps)
    if waiting:  # shown with the free estimate too, so the next step is known before anyone types --yes
        print("NOT READY: these steps come before the paid run, in this order:\n" + "\n".join("  " + x for x in waiting), file=sys.stderr)
    require_yes(a.yes, f"{len(evals)} tasks x 2 arms x {a.reps} reps = {n_gen} generations + "
                       f"{n_judged * 2 * a.reps} judge calls (judge={a.judge}, "
                       f"substrate={a.substrate})")
    if waiting:
        sys.exit(2)

    sub = make_substrate(a.substrate)
    # 'auto' resolves per judge.AUTO_ORDER; raises with remedy if none. Script checks only: no judge.
    judge = make_judge(a.judge) if n_judged else None
    if judge and judge.fallback_note:
        print("NOTE: " + judge.fallback_note, file=sys.stderr)
    tasks = [e["task"] for e in evals]
    gen = []
    for rep in range(1, a.reps + 1):
        rows = sub.run(tasks, arms)
        for g in rows:
            g["rep"] = rep
        gen.extend(rows)
    # resolve prompt_id (task index from the substrate) back to the eval id; promptfoo may echo it as
    # a string, native as an int. A non-numeric value is assumed to already be an eval id.
    for g in gen:
        pid = g["prompt_id"]
        if isinstance(pid, int):
            g["prompt_id"] = evals[pid]["id"]
        elif isinstance(pid, str) and pid.isdigit():
            g["prompt_id"] = evals[int(pid)]["id"]
    crashes = []
    cells, errs = grade_all(gen, evals_by_id, judge,
                            run_check=functools.partial(run_check, crashes=crashes))
    report = {"skill_evals": a.evals, "judge": judge.name if judge else "none (script checks only)",
              "n_tasks": len(evals),
              "n_reps": a.reps, "errors": errs, **aggregate(cells, practical=a.practical),
              "consistency": consistency(cells, evals_by_id)}
    if judge and judge.fallback_note:  # same-family judge: the caveat travels with the numbers
        report["judge_fallback"] = judge.fallback_note
    if crashes:  # scored not met, as exit 1 says: the reader decides whether the check is broken
        report["checks_that_crashed"] = crashes
        print(f"WARNING: {len(crashes)} check runs ended in an uncaught Python exception and were "
              f"scored not met. If the check is broken and not the reply, fix it and run again: "
              f"{crashes[0]}", file=sys.stderr)
    if gaps:  # unverified isolation: same pattern, a possible confounded null
        report["arm_isolation_unverified"] = gaps
    js = report_json(report)
    if a.out == "-":
        print(js)
    else:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(js)


if __name__ == "__main__":
    main()
