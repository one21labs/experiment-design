#!/usr/bin/env python3
"""What the real grok CLI offers and tells its model when judge.py and crossfamily_judge.py call it.

  python3 grok_offer.py      ($GROK_BIN names a grok that is not on PATH)

SENDS NOTHING TO XAI: the CLI talks to a made-up model server on this computer (127.0.0.1), with a
grok home that holds a copy of its bundled skills and no sign-in, and every other address goes to a
dead proxy. Run it after an update of the grok CLI and after a change to either caller; CI has no
grok, so it is not a *_test.py. Exit 0: no tool but todo_write (and session_title, with which the
CLI names its session), and no home folder or login name in any request. 1: a miss, named.
"""
import getpass, json, os, re, shutil, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge  # noqa: E402
import crossfamily_judge  # noqa: E402

MODEL = "grok-4.5"
SEEN = []


class Server(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
        base = {"id": "c1", "object": "chat.completion.chunk", "created": 1, "model": MODEL}
        said = {"index": 0, "delta": {"role": "assistant", "content": "{}"}, "finish_reason": None}
        end = {"index": 0, "delta": {}, "finish_reason": "stop"}
        use = {"prompt_tokens": 7, "completion_tokens": 1, "total_tokens": 8}
        parts = [dict(base, choices=[said]), dict(base, choices=[end], usage=use)]
        out = ("".join(f"data: {json.dumps(p)}\n\n" for p in parts) + "data: [DONE]\n\n").encode()
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)


def misses(requests):
    """Pure: what the requests hold that they must not."""
    offered = {(t.get("function") or t).get("name") or t.get("type")
               for r in requests for t in r.get("tools") or []}
    out = []
    extra = sorted(offered - {"todo_write", "session_title"})
    if extra:
        out.append(f"tools beside todo_write: {', '.join(extra)}. Close them in GROK_SANDBOX "
                   f"(judge.py)")
    text = json.dumps(requests)
    found = (re.search(r"[^\"\s`]*[\\/]Users[\\/][^\"\s`]*", text)
             or re.search(re.escape(getpass.getuser()), text, re.I))
    if found:
        out.append(f"a home folder or the login name ({found[0]}). Close it in grok_homes() "
                   f"(outside_call.py)")
    return out


def main():
    grok = judge.GrokJudge().bin
    if not (os.path.isfile(grok) or os.path.isfile(grok + ".exe")):
        sys.exit(f"No grok at {grok}, so nothing was checked. Set $GROK_BIN to its full path.")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Server)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bundled = os.path.join(os.environ.get("GROK_HOME") or os.path.expanduser("~/.grok"), "bundled")
    for name in [k for k in os.environ if k.upper().startswith(("XAI", "GROK"))]:
        del os.environ[name]
    os.environ.update(dict.fromkeys(("HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY"), "http://127.0.0.1:9"),
                      NO_PROXY="127.0.0.1", DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
                      GROK_TELEMETRY_ENABLED="0", GROK_BIN=grok)
    crossfamily_judge.GROK = grok
    callers = (("judge.py", lambda: judge.GrokJudge().grade("Say ok.", judge.PROBE_SCHEMA)),
               ("crossfamily_judge.py", lambda: crossfamily_judge.call_grok("Say ok.")))
    bad = 0
    home = tempfile.mkdtemp(prefix="grok-offer-")
    try:
        if os.path.isdir(bundled):
            shutil.copytree(bundled, os.path.join(home, "bundled"))
        with open(os.path.join(home, "config.toml"), "w", encoding="utf-8") as f:
            f.write(f'[models]\ndefault = "{MODEL}"\n\n[model."{MODEL}"]\nmodel = "{MODEL}"\n'
                    f'base_url = "http://127.0.0.1:{server.server_port}/v1"\napi_key = "made-up"\n'
                    f'api_backend = "chat_completions"\ncontext_window = 200000\n')
        os.environ["GROK_HOME"] = home
        for name, ask in callers:
            del SEEN[:]
            try:
                said = str(ask())
            except judge.JudgeError as e:  # the made-up reply is no grade; only the request matters
                said = str(e)
            if not any("Say ok." in json.dumps(r) and "todo_write" in json.dumps(r.get("tools"))
                       for r in SEEN):
                bad += 1
                print(f"{name}: MISS: its question never reached the made-up server ({said[-500:]}).\n"
                      f"  An unknown option means this version dropped it: change GROK_SANDBOX in judge.py.")
                continue
            found = misses(SEEN)
            bad += len(found)
            for line in found:
                print(f"{name}: MISS: {line}")
            if not found:
                print(f"{name}: OK: no tool but todo_write, no home folder or login name.")
    finally:
        shutil.rmtree(home, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
