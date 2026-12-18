import json, os, shutil, sys, tempfile, threading, time, unittest, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TMPDIR", "/tmp")
from pc_coordinator.coordinator import Coordinator
from pc_coordinator.workflows import list_workflows, start_workflow
from pc_coordinator.runner import Runner, _group_members
from pc_coordinator.headless import make_server, ensure_token

APPS = [
    {"id": "test-editor", "name": "Test Editor", "exec": "testedit", "icon": "",
     "category": "Office", "categories_raw": [], "source": "x", "kind": "desktop"},
    {"id": "libreoffice-calc", "name": "LibreOffice Calc", "exec": "soffice --calc --norestore",
     "icon": "", "category": "Office", "categories_raw": [], "source": "x", "kind": "desktop"},
]

def make_coord(tmp, apps=None):
    c = Coordinator(root=Path(tmp) / "data", apps=apps if apps is not None else APPS)
    c.store.ensure_app_compartments(c.apps)
    return c

def write_pack(coord, wf):
    d = Path(coord.root) / "workflows"; d.mkdir(parents=True, exist_ok=True)
    name = wf["name"].lower().replace(" ", "-").replace("/", "-")
    (d / f"{name}.json").write_text(json.dumps(wf))
    return next(w for w in list_workflows(coord.root) if w["name"] == wf["name"])

def step(role, action=None, deps=None, gate="none", job="Do the job."):
    s = {"role": role, "job": job, "inputs": ["in"], "outputs": ["out"],
         "handoff_to": "next", "apps": ["utilities"], "gate": gate,
         "crew": ["Worker", "Records Keeper"], "depends_on": deps or []}
    if action is not None:
        s["action"] = action
    return s

def run_until_blocked(runner, coord, pid, rounds=10):
    for _ in range(rounds):
        summary = runner.run_project(pid)
        waiting = [t for t in coord.list_tasks() if t["status"] == "waiting_gate"]
        if not waiting:
            return summary
        for t in waiting:
            runner.approve_task(t["id"])
    return summary

class CommandTests(unittest.TestCase):
    def test_run_command_success_and_failure_halts(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Cmd Pack", "purpose": "test", "steps": [
                step("Good", {"type": "run_command", "argv": ["{python}", "-c",
                     "open('marker.txt','w').write('ran')"]}),
                step("Bad", {"type": "run_command", "argv": ["{python}", "-c",
                     "import sys; print('boom'); sys.exit(3)"]}, deps=["Good"]),
                step("After", {"type": "write_file", "path": "after.txt", "content": "x"},
                     deps=["Bad"]),
            ]})
            res = start_workflow(c, wf, "Cmd Project", source="gui")
            pid = res["project"]["id"]
            summary = Runner(c).run_project(pid)
            tasks = {t["role"]: c.get_task(t["id"]) for t in res["tasks"]}
            self.assertEqual(tasks["Good"]["status"], "done")
            self.assertEqual(tasks["Good"]["execution"]["exit_code"], 0)
            self.assertEqual(tasks["Bad"]["status"], "failed")
            self.assertEqual(tasks["Bad"]["execution"]["exit_code"], 3)
            self.assertEqual(summary["failed"], tasks["Bad"]["id"])
            self.assertEqual(tasks["After"]["status"], "queued")  # halted, not faked done
            work = Path(res["project"]["folder"]) / "work"
            self.assertEqual((work / "marker.txt").read_text(), "ran")
            log = Path(tasks["Bad"]["execution"]["log_path"])
            self.assertTrue(log.exists() and "boom" in log.read_text())

    def test_write_file_and_manual_step_untouched(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Write Pack", "purpose": "test", "steps": [
                step("Writer", {"type": "write_file", "path": "docs/note.txt",
                                "content": "hello {project_name}"}),
                step("Human", None, deps=["Writer"]),
            ]})
            res = start_workflow(c, wf, "Write Project", source="gui")
            Runner(c).run_project(res["project"]["id"])
            tasks = {t["role"]: c.get_task(t["id"]) for t in res["tasks"]}
            self.assertEqual(tasks["Writer"]["status"], "done")
            work = Path(res["project"]["folder"]) / "work"
            self.assertEqual((work / "docs" / "note.txt").read_text(), "hello Write Project")
            self.assertEqual(tasks["Human"]["status"], "queued")
            self.assertTrue(tasks["Human"]["manual"])

class GateTests(unittest.TestCase):
    def test_gate_action_pauses_then_approve_continues(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Gate Pack", "purpose": "test", "steps": [
                step("Gate", {"type": "gate", "message": "ok?"}),
                step("After", {"type": "write_file", "path": "after.txt", "content": "yes"},
                     deps=["Gate"]),
            ]})
            res = start_workflow(c, wf, "Gate Project", source="gui")
            r = Runner(c)
            r.run_project(res["project"]["id"])
            tasks = {t["role"]: c.get_task(t["id"]) for t in res["tasks"]}
            self.assertEqual(tasks["Gate"]["status"], "waiting_gate")
            self.assertEqual(tasks["After"]["status"], "queued")
            r.approve_task(tasks["Gate"]["id"])
            self.assertEqual(c.get_task(tasks["Gate"]["id"])["status"], "done")
            r.run_project(res["project"]["id"])
            self.assertEqual(c.get_task(tasks["After"]["id"])["status"], "done")

    def test_gated_step_waits_for_approval(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Gated Step Pack", "purpose": "test", "steps": [
                step("Risky", {"type": "write_file", "path": "r.txt", "content": "x"},
                     gate="user approves first"),
            ]})
            res = start_workflow(c, wf, "Gated Project", source="gui")
            r = Runner(c)
            r.run_project(res["project"]["id"])
            t = c.get_task(res["tasks"][0]["id"])
            self.assertEqual(t["status"], "waiting_gate")
            self.assertFalse((Path(res["project"]["folder"]) / "work" / "r.txt").exists())
            r.approve_task(t["id"])
            r.run_project(res["project"]["id"])
            self.assertEqual(c.get_task(t["id"])["status"], "done")

class EmergencyStopTests(unittest.TestCase):
    def test_stop_blocks_new_executions_not_running(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Slow Pack", "purpose": "test", "steps": [
                step("Slow", {"type": "run_command", "argv": ["{python}", "-c",
                     "import time; time.sleep(3)"]}),
                step("Next", {"type": "write_file", "path": "n.txt", "content": "x"},
                     deps=["Slow"]),
            ]})
            res = start_workflow(c, wf, "Slow Project", source="gui")
            r = Runner(c)
            th = threading.Thread(target=r.run_project, args=(res["project"]["id"],))
            th.start()
            time.sleep(1.0)
            c.set_stop(True)
            th.join(timeout=15)
            self.assertFalse(th.is_alive())
            tasks = {t["role"]: c.get_task(t["id"]) for t in res["tasks"]}
            self.assertEqual(tasks["Slow"]["status"], "done")   # running work finished
            self.assertEqual(tasks["Next"]["status"], "queued")  # new execution blocked
            c.set_stop(False)

class LaunchAppTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("soffice") and os.environ.get("DISPLAY"),
                         "needs soffice and a display (run under Xvfb)")
    def test_launch_and_stop_real_desktop_app(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = write_pack(c, {"name": "Launch Pack", "purpose": "test", "steps": [
                step("Open Sheet", {"type": "launch_app", "app_id": "libreoffice-calc"}),
            ]})
            res = start_workflow(c, wf, "Launch Project", source="gui")
            r = Runner(c)
            summary = r.run_project(res["project"]["id"])
            t = c.get_task(res["tasks"][0]["id"])
            self.assertEqual(t["status"], "done", t.get("result"))
            pid = t["execution"]["pid"]
            self.assertTrue(pid)
            procs = r.processes.list(project_id=res["project"]["id"])
            self.assertEqual(len(procs), 1)
            self.assertEqual(procs[0]["status"], "running")
            self.assertTrue(r.processes.is_alive(procs[0]))
            # wait until the real application binary (soffice.bin) is actually
            # up inside the tracked process group — not just its launcher
            pgid = procs[0]["pgid"]
            seen_bin = False
            deadline = time.time() + 30
            while time.time() < deadline and not seen_bin:
                for member in _group_members(pgid):
                    try:
                        cmd = Path(f"/proc/{member}/cmdline").read_bytes().replace(b"\0", b" ")
                        if b"soffice.bin" in cmd:
                            seen_bin = True; break
                    except OSError:
                        continue
                if not seen_bin:
                    time.sleep(0.3)
            self.assertTrue(seen_bin, "soffice.bin never appeared in the process group")
            self.assertTrue(r.processes.is_alive(procs[0]))
            stopped = r.processes.stop(pid)
            self.assertEqual(stopped["status"], "stopped")
            self.assertEqual(_group_members(stopped["pgid"]), [])

class FullStackE2ETests(unittest.TestCase):
    def test_full_stack_end_to_end(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = next(w for w in list_workflows(c.root) if w["name"] == "Full-Stack Development")
            res = start_workflow(c, wf, "E2E App", source="gui", brief="A small notes app.")
            pid = res["project"]["id"]
            r = Runner(c)
            run_until_blocked(r, c, pid)
            tasks = [t for t in c.list_tasks() if t.get("project_id") == pid]
            self.assertEqual(len(tasks), 8)
            for t in tasks:
                self.assertEqual(t["status"], "done", f"{t.get('role')}: {t.get('result')}")
                self.assertEqual(t["execution"]["exit_code"], 0, t.get("role"))
            work = Path(res["project"]["folder"]) / "work"
            for rel in ("PLAN.md", "SPEC.md", "frontend/index.html", "frontend/styles.css",
                        "frontend/app.js", "backend/server.py", "backend/health-check.json",
                        "data/schema.sql", "data/app.db", "data/db-verify.json",
                        "qa-results.json", "dist/app-package.zip",
                        "dist/app-package.zip.sha256", "RUN-RECORD.md"):
                p = work / rel
                self.assertTrue(p.exists() and p.stat().st_size > 0, rel)
            self.assertIn("A small notes app.", (work / "SPEC.md").read_text())
            health = json.loads((work / "backend" / "health-check.json").read_text())
            self.assertTrue(health["ok"])
            self.assertEqual(health["response"]["http_status"], 200)
            self.assertEqual(health["response"]["body"]["status"], "ok")
            qa = json.loads((work / "qa-results.json").read_text())
            self.assertTrue(qa["ok"])
            record = (work / "RUN-RECORD.md").read_text()
            for role in ("Frontend", "Backend/API", "Database", "Records Keeper"):
                self.assertIn(role, record)

class ExecutionApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.coord = make_coord(self.tmp.name)
        self.server = make_server(self.coord, port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.token = ensure_token(self.coord.root)
    def tearDown(self):
        self.server.shutdown(); self.tmp.cleanup()
    def req(self, path, method="GET", data=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.token}"})
        try:
            with urllib.request.urlopen(r) as resp: return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())

    def test_run_approve_and_processes_endpoints(self):
        wf = write_pack(self.coord, {"name": "Api Pack", "purpose": "test", "steps": [
            step("Gate", {"type": "gate", "message": "ok?"}),
            step("Write", {"type": "write_file", "path": "w.txt", "content": "done"},
                 deps=["Gate"]),
        ]})
        code, res = self.req("/workflows/Api%20Pack/start", "POST",
                             {"project": "Api Project", "brief": "brief text"})
        self.assertEqual(code, 201)
        pid = res["project"]["id"]
        self.assertEqual(res["workflow"]["brief"], "brief text")
        code, out = self.req(f"/projects/{pid}/run", "POST", {})
        self.assertEqual(code, 200)
        statuses = {t["role"]: t["status"] for t in out["tasks"]}
        self.assertEqual(statuses["Gate"], "waiting_gate")
        gate_id = next(t["id"] for t in out["tasks"] if t["role"] == "Gate")
        code, approved = self.req(f"/tasks/{gate_id}/approve", "POST", {})
        self.assertEqual(code, 200); self.assertEqual(approved["status"], "done")
        code, out = self.req(f"/projects/{pid}/run", "POST", {})
        statuses = {t["role"]: t["status"] for t in out["tasks"]}
        self.assertEqual(statuses["Write"], "done")
        # GUI state is the same records (same coordinator files)
        self.assertEqual([t["id"] for t in self.req("/tasks")[1]],
                         [t["id"] for t in self.coord.list_tasks()])
        code, procs = self.req("/processes")
        self.assertEqual(code, 200); self.assertEqual(procs, [])
        code, _ = self.req("/processes/999999/stop", "POST", {})
        self.assertEqual(code, 400)

if __name__ == "__main__":
    unittest.main(verbosity=2)
