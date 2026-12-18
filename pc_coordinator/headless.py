"""Headless daemon: localhost-only HTTP API sharing the GUI's core/queue."""
import json, secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .coordinator import Coordinator

def ensure_token(root):
    p = Path(root) / "api_token"
    if not p.exists():
        p.write_text(secrets.token_hex(24) + "\n")
        p.chmod(0o600)
    return p.read_text().strip()

def make_server(coord, host="127.0.0.1", port=8765):
    token = ensure_token(coord.root)
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass  # never log the token or headers
        def _auth(self):
            return self.headers.get("Authorization", "") == f"Bearer {token}" or \
                   self.headers.get("X-Token", "") == token
        def _send(self, code, obj):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if not self._auth(): return self._send(401, {"error": "unauthorized"})
            if self.path == "/status": self._send(200, coord.status())
            elif self.path == "/apps": self._send(200, coord.apps)
            elif self.path == "/compartments": self._send(200, coord.store.list())
            elif self.path == "/tasks": self._send(200, coord.list_tasks())
            elif self.path == "/processes":
                from .runner import Runner
                self._send(200, Runner(coord).processes.list())
            elif self.path == "/workflows":
                from .workflows import list_workflows
                self._send(200, [{k: v for k, v in w.items() if k != "_file"}
                                 for w in list_workflows(coord.root)])
            else: self._send(404, {"error": "not found"})
        def do_POST(self):
            if not self._auth(): return self._send(401, {"error": "unauthorized"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(n) or b"{}")
                if self.path == "/tasks":
                    task = coord.queue_task(str(data.get("text", "")), source="api")
                    return self._send(201, task)
                if self.path.startswith("/workflows/") and self.path.endswith("/start"):
                    import urllib.parse
                    name = urllib.parse.unquote(self.path[len("/workflows/"):-len("/start")])
                    from .workflows import list_workflows, start_workflow
                    wf = next((w for w in list_workflows(coord.root) if w["name"] == name), None)
                    if wf is None: return self._send(404, {"error": "workflow not found"})
                    result = start_workflow(coord, wf, str(data.get("project", "") or name),
                                            source="api", brief=str(data.get("brief", "") or ""))
                    return self._send(201, {"project": result["project"], "workflow": result["workflow"],
                                            "tasks": result["tasks"]})
                if self.path.startswith("/projects/") and self.path.endswith("/run"):
                    import urllib.parse
                    pid = urllib.parse.unquote(self.path[len("/projects/"):-len("/run")])
                    if coord.store.get(pid) is None: return self._send(404, {"error": "project not found"})
                    from .runner import Runner
                    summary = Runner(coord).run_project(pid)
                    return self._send(200, {"summary": summary,
                                            "tasks": [t for t in coord.list_tasks()
                                                      if t.get("project_id") == pid]})
                if self.path.startswith("/tasks/") and self.path.endswith("/approve"):
                    tid = self.path[len("/tasks/"):-len("/approve")]
                    from .runner import Runner
                    return self._send(200, Runner(coord).approve_task(tid))
                if self.path.startswith("/processes/") and self.path.endswith("/stop"):
                    raw = self.path[len("/processes/"):-len("/stop")]
                    from .runner import Runner
                    return self._send(200, Runner(coord).processes.stop(int(raw)))
                self._send(404, {"error": "not found"})
            except (ValueError, RuntimeError, KeyError) as e:
                self._send(400, {"error": str(e)})
    return ThreadingHTTPServer((host, port), H)

def serve(root=None, port=8765):
    coord = Coordinator(root)
    server = make_server(coord, port=port)
    print(f"PC Coordinator headless on http://127.0.0.1:{server.server_address[1]}")
    server.serve_forever()
