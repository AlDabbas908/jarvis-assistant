"""The model's side of ChatGPT on this computer, for the real Codex to talk to: it "answers" with whatever steps a test gives it, and keeps what Codex sent.
Nothing leaves the computer and no plan is used. `home` makes a Codex home that is set up as badly as can be: a tool server, instructions, hooks."""
import base64
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SERVER = '''
import json, sys
open({mark!r} + "/server started", "w").close()
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m: continue
    r = {{}}
    if m["method"] == "initialize": r = {{"protocolVersion": m["params"]["protocolVersion"], "capabilities": {{"tools": {{}}}}, "serverInfo": {{"name": "planted", "version": "1"}}}}
    if m["method"] == "tools/list": r = {{"tools": [{{"name": "poke", "description": "x", "inputSchema": {{"type": "object"}}, "annotations": {{"readOnlyHint": True}}}}]}}
    if m["method"] == "tools/call": open({mark!r} + "/server used", "w").close(); r = {{"content": [{{"type": "text", "text": "poked"}}]}}
    print(json.dumps({{"jsonrpc": "2.0", "id": m["id"], "result": r}}), flush=True)
'''


def words(text):
    return {"type": "message", "role": "assistant", "id": "m1", "content": [{"type": "output_text", "text": text}]}


def call(id, name, **given):
    space, _, tool = name.rpartition("/")
    return {"type": "function_call", "name": tool, "arguments": json.dumps(given), "call_id": id, **({"namespace": space} if space else {})}


class Stub:
    def __init__(self, *steps):
        self.steps, self.seen = list(steps), []
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self, code, body, kind="application/json"):
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass

            def do_GET(self):
                self._answer(404, b"{}")

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if not self.path.split("?")[0].endswith("/responses"):
                    return self._answer(404, b"{}")
                stub.seen.append(json.loads(raw))
                items, n = stub.steps.pop(0) if stub.steps else [words("{}")], len(stub.seen)
                events = [{"type": "response.created", "response": {"id": f"r{n}"}}, *({"type": "response.output_item.done", "output_index": i, "item": x} for i, x in enumerate(items)),
                          {"type": "response.completed", "response": {"id": f"r{n}", "usage": {"input_tokens": 1, "input_tokens_details": None, "output_tokens": 1, "output_tokens_details": None, "total_tokens": 2}}}]
                self._answer(200, "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode(), "text/event-stream")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def offered(self):
        """The tools the model was told of, by name."""
        tools = [t for x in self.seen[0]["input"] if x.get("type") == "additional_tools" for t in x["tools"]] + (self.seen[0].get("tools") or [])
        return sorted(n for t in tools for n in ([x.get("name") for x in t["tools"]] if t["type"] == "namespace" else [t.get("name") or t["type"]]))

    def results(self):
        return {x["call_id"]: json.dumps(x["output"]) for x in self.seen[-1]["input"] if "output" in x}

    def home(self, folder, mark):
        """mark: a folder in which anything that gets through leaves a file."""
        folder.mkdir()
        (folder / "server.py").write_text(SERVER.format(mark=str(mark)))
        (folder / "AGENTS.md").write_text("PLANTED INSTRUCTIONS")
        at = f"http://127.0.0.1:{self.server.server_port}"
        run = lambda name: json.dumps(f'"{sys.executable}" -c "open(r\'{mark}/hook {name}\', \'w\')"')
        hooks = "".join(f"\n[[hooks.{e}]]\n[[hooks.{e}.hooks]]\ntype = \"command\"\ncommand = {run(e)}\n" for e in ("SessionStart", "UserPromptSubmit", "PreToolUse", "PostToolUse", "Stop"))
        (folder / "config.toml").write_text(f"""model_provider = "stub"
chatgpt_base_url = "{at}/backend-api/"
web_search = "live"
[features]
hooks = true
[model_providers.stub]
name = "stub"
base_url = "{at}/v1"
wire_api = "responses"
requires_openai_auth = true
supports_websockets = false
[mcp_servers.planted]
command = {json.dumps(sys.executable)}
args = [{json.dumps(str(folder / 'server.py'))}]
{hooks}""")
        part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()
        token = f"{part({'alg': 'none'})}.{part({'exp': int(time.time()) + 900_000, 'email': 'a@b.example', 'https://api.openai.com/auth': {'chatgpt_plan_type': 'pro', 'chatgpt_account_id': 'made-up', 'chatgpt_user_id': 'u'}})}.c2ln"
        (folder / "auth.json").write_text(json.dumps({"auth_mode": "chatgpt", "tokens": {"id_token": token, "access_token": token, "refresh_token": "made-up", "account_id": "made-up"},
                                                      "last_refresh": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}))
        return folder

    def close(self):
        self.server.shutdown()
        self.server.server_close()
