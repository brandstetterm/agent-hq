"""Real OpenCode and Codex against a fake model: do our hooks hold there? Needs the CLIs, so it runs only with
AGENT_HQ_LIVE=1 (Codex: `codex` in PATH or AGENT_HQ_CODEX). No network, no account, no settings of the user are used."""
import http.server
import json
import os
import shutil
import socket
import subprocess
import threading
import time
import unittest
import urllib.request
from pathlib import Path

import hq
import loop
from _fixture import Project, call, gate, sh

CODEX = os.environ.get("AGENT_HQ_CODEX") or shutil.which("codex")
ROLE_TASK = "task of the role"
ROLE_STEPS = ("cat big.txt",)
IS_LIVE = os.environ.get("AGENT_HQ_LIVE") == "1"


class FakeModel(http.server.ThreadingHTTPServer):
    """Plays a list of steps: {"tool", "args"} or {"text"}. `seen` holds the last input item of each request."""

    def __init__(self, steps, role_steps):
        self.steps, self.role_steps, self.seen = list(steps), list(role_steps), []
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.answer(b'{"object":"list","data":[],"models":[]}', "application/json")

    def answer(self, body, kind):
        self.send_response(200)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        srv, step = self.server, {"text": "title"}
        if body.get("tools"):
            items = body.get("input") or body.get("messages")
            srv.seen.append(json.dumps(items[-1]))
            is_role = any(i.get("role") == "user" and ROLE_TASK in json.dumps(i) for i in items)
            steps = srv.role_steps if is_role else srv.steps
            step = steps.pop(0) if steps else {"text": "WORKING: out of steps"}
        n = len(srv.seen)
        events = self.as_responses(step, n) if self.path.endswith("/responses") else self.as_chat(step, n)
        self.answer("".join(f"data: {e if isinstance(e, str) else json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream")

    @staticmethod
    def as_responses(step, n):
        if "tool" in step:
            item = {"type": "function_call", "id": f"f{n}", "call_id": f"c{n}", "name": step["tool"], "arguments": json.dumps(step["args"])}
            item.update({"namespace": step["ns"]} if "ns" in step else {})
        else:
            item = {"type": "message", "id": f"m{n}", "role": "assistant", "content": [{"type": "output_text", "text": step["text"]}]}
        return [{"type": "response.created", "response": {"id": f"r{n}"}},
                {"type": "response.output_item.done", "output_index": 0, "item": item},
                {"type": "response.completed", "response": {"id": f"r{n}", "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}}}]

    @staticmethod
    def as_chat(step, n):
        base = {"id": f"x{n}", "object": "chat.completion.chunk", "created": 1, "model": "fake"}
        delta = {"role": "assistant"}
        if "tool" in step:
            delta["tool_calls"] = [{"index": 0, "id": f"c{n}", "type": "function",
                                    "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]
        else:
            delta["content"] = step["text"]
        return [{**base, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls" if "tool" in step else "stop"}],
                 "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}, "[DONE]"]


@unittest.skipUnless(IS_LIVE, "AGENT_HQ_LIVE=1 runs real harnesses")
class Live(Project):
    def setUp(self):
        super().setUp()
        self.profile(gate("true"))
        sh(self.root, "git", "init", "-q", "-b", "main")
        (self.root / "notes" / "build").mkdir(parents=True)
        (self.root / "big.txt").write_text("line\n" * 900)
        call(hq.main, "new", "build", "--slug", "demo", "--title", "Demo")

    def install(self, name):
        rc, out = call(hq.main, "harness", "install", name)
        self.assertEqual(rc, 0, out)

    def steps(self, shell, spawn):
        """What the model tries, in order."""
        return [shell(f"git -C {self.wt} push origin feat/x"),
                shell("gh api -X POST repos/acme/web/issues"),
                shell(f"python3 {loop.__file__} start B-001 --flow fast"),
                spawn, shell("sleep 2"), {"text": "I stop here"}, {"text": "WORKING: next step"}]

    def check(self, seen, sid):
        text = "\n".join(seen)
        self.assertIn("push gate: no gate record", text)
        self.assertIn("AGENT_HQ_ALLOW_API_WRITE=1", text)
        self.assertIn("big.txt has more than 400 lines", text)
        self.assertIn("agent-hq loop: the turn ends without a stop line", text)
        self.assertEqual(loop.read_state(self.prof, "B-001")["sid"], sid)

    @unittest.skipUnless(CODEX, "codex not found")
    def test_codex(self):
        self.install("codex")
        shell = lambda cmd: {"tool": "exec_command", "args": {"cmd": cmd}}  # noqa: E731
        steps = self.steps(shell, {"tool": "spawn_agent", "ns": "multi_agent_v1", "args": {"agent_type": "agent-hq-reviewer", "message": ROLE_TASK}})
        model = FakeModel(steps, [shell(c) for c in ROLE_STEPS])
        self.addCleanup(model.server_close)
        home = self.root.parent / "codex-home"
        home.mkdir()
        (home / "config.toml").write_text(
            'model = "fake"\nmodel_provider = "fake"\napproval_policy = "never"\nsandbox_mode = "workspace-write"\n'
            f'[model_providers.fake]\nname = "fake"\nbase_url = "http://127.0.0.1:{model.server_port}/v1"\nwire_api = "responses"\n'
            f'[projects."{self.root}"]\ntrust_level = "trusted"\n')
        r = subprocess.run([CODEX, "exec", "--dangerously-bypass-hook-trust", "--json", "go"], cwd=self.root, text=True,
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=120, env={**os.environ, "CODEX_HOME": str(home)})
        sid = json.loads(next(x for x in r.stdout.splitlines() if "thread.started" in x))["thread_id"]
        self.check(model.seen, sid)

    @unittest.skipUnless(shutil.which("opencode"), "opencode not found")
    def test_opencode(self):
        self.install("opencode")
        shell = lambda cmd: {"tool": "bash", "args": {"command": cmd, "description": "x"}}  # noqa: E731
        model = FakeModel(self.steps(shell, {"tool": "task", "args": {"description": "r", "prompt": ROLE_TASK, "subagent_type": "agent-hq-reviewer"}}),
                          [shell(c) for c in ROLE_STEPS])
        self.addCleanup(model.server_close)
        (self.root / "opencode.json").write_text(json.dumps({
            "model": "fake/fake", "small_model": "fake/fake", "permission": {"*": "allow"},
            "provider": {"fake": {"npm": "@ai-sdk/openai-compatible", "models": {"fake": {"tool_call": True}},
                                  "options": {"baseURL": f"http://127.0.0.1:{model.server_port}/v1", "apiKey": "x"}}}}))
        xdg = {f"XDG_{k}_HOME": str(self.root.parent / "xdg" / k) for k in ("CONFIG", "DATA", "STATE", "CACHE")}
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = subprocess.Popen(["opencode", "serve", "--port", str(port)], cwd=self.root, env={**os.environ, **xdg},
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.terminate)

        def api(path, body):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", json.dumps(body).encode(), {"content-type": "application/json"})
            return json.loads(urllib.request.urlopen(req, timeout=150).read())

        for _ in range(240):
            try:
                sid = api("/session", {})["id"]
                break
            except OSError:
                time.sleep(0.5)
        api(f"/session/{sid}/message", {"parts": [{"type": "text", "text": "go"}]})
        for _ in range(60):  # the plugin sends the session on by itself
            if not model.steps:
                break
            time.sleep(0.5)
        self.check(model.seen, sid)


if __name__ == "__main__":
    unittest.main()
