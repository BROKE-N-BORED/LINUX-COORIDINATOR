import json, os, sys, tempfile, threading, unittest, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("TMPDIR", "/tmp")
from pc_coordinator.discovery import parse_desktop, discover
from pc_coordinator.compartments import CompartmentStore
from pc_coordinator.coordinator import Coordinator, TASK_FIELDS
from pc_coordinator.workflows import validate_workflow, load_workflow, start_workflow, list_workflows, builtin_packs_dir
from pc_coordinator.headless import make_server, ensure_token

DESKTOP = """[Desktop Entry]
Type=Application
Name=Test Editor
Exec=testedit %F
Icon=testedit
Categories=TextEditor;Utility;
"""

def make_coord(tmp, apps=None):
    apps = apps if apps is not None else [
        {"id": "test-editor", "name": "Test Editor", "exec": "testedit", "icon": "",
         "category": "Office", "categories_raw": [], "source": "x", "kind": "desktop"},
        {"id": "dev-tool", "name": "Dev Tool", "exec": "devtool", "icon": "",
         "category": "Development", "categories_raw": [], "source": "x", "kind": "desktop"}]
    c = Coordinator(root=Path(tmp) / "data", apps=apps)
    c.store.ensure_app_compartments(apps)
    return c

class DiscoveryTests(unittest.TestCase):
    def test_parse_desktop(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            p = Path(d) / "x.desktop"; p.write_text(DESKTOP)
            a = parse_desktop(p)
            self.assertEqual(a["name"], "Test Editor")
            self.assertEqual(a["exec"], "testedit")
            self.assertEqual(a["category"], "Office")
    def test_parse_hidden_skipped(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            p = Path(d) / "x.desktop"; p.write_text(DESKTOP + "NoDisplay=true\n")
            self.assertIsNone(parse_desktop(p))
    def test_discover_path(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            f = Path(d) / "mytool"; f.write_text("#!/bin/sh\n"); f.chmod(0o755)
            apps = discover(desktop_dirs=[], path_dirs=[d])
            self.assertIn("mytool", [a["id"] for a in apps])

class CompartmentTests(unittest.TestCase):
    def test_create(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            s = CompartmentStore(Path(d))
            cfg = s.create("My Project", kind="project")
            folder = Path(cfg["folder"])
            self.assertTrue((folder / "logs").is_dir() and (folder / "work").is_dir())
            self.assertTrue((folder / "config.json").exists())
            s.add_app(cfg["id"], "test-editor")
            self.assertEqual(s.get(cfg["id"])["apps"], ["test-editor"])

class QueueTests(unittest.TestCase):
    def test_routing_and_lifecycle(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            proj = c.store.create("Editor Project", kind="project", apps=["test-editor"])
            t = c.queue_task("please use test editor for notes", source="gui")
            self.assertEqual(t["project_id"], proj["id"]); self.assertEqual(t["app_id"], "test-editor")
            done = c.process_next()
            self.assertEqual(done["status"], "done")
            work = Path(c.root) / "compartments" / proj["id"] / "work"
            self.assertTrue(any(work.glob("task-*.txt")))
    def test_emergency_stop_blocks_new_not_running(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            t = c.queue_task("dev tool build", source="gui")
            c.set_stop(True)
            with self.assertRaises(RuntimeError): c.queue_task("another", source="gui")
            self.assertIsNone(c.process_next())  # running work not killed; queued stays queued
            self.assertEqual(c.get_task(t["id"])["status"], "queued")
            c.set_stop(False)
            self.assertEqual(c.process_next()["status"], "done")
    def test_records_dedupe(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            c.queue_task("dev tool build", source="gui")
            line = c.log_path.read_text().splitlines()[0]
            with open(c.log_path, "a") as fh: fh.write(line + "\n" + line + "\n")
            r = c.records_keeper()
            self.assertEqual(r["duplicates_removed"], 2); self.assertEqual(r["gaps"], [])

class WorkflowTests(unittest.TestCase):
    def test_packs_valid(self):
        wfs = list_workflows(Path(tempfile.mkdtemp(dir="/tmp")))
        names = [w["name"] for w in wfs]
        self.assertIn("Full-Stack Development", names); self.assertIn("Blank Workflow", names)
        fs = next(w for w in wfs if w["name"] == "Full-Stack Development")
        self.assertEqual([s["role"] for s in fs["steps"]],
            ["Coordinator", "Spec/Planner", "Frontend", "Backend/API", "Database",
             "Testing/QA", "Build/Release", "Records Keeper"])
    def test_missing_job_invalid(self):
        wf = {"name": "X", "purpose": "Y", "steps": [
            {"role": "R", "job": "", "inputs": ["a"], "outputs": ["b"], "handoff_to": "Z",
             "apps": ["utilities"], "gate": "none", "crew": ["c"], "depends_on": []}]}
        self.assertTrue(any("job" in e for e in validate_workflow(wf)))
    def test_instantiation_order_and_compartment(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as d:
            c = make_coord(d)
            wf = next(w for w in list_workflows(c.root) if w["name"] == "Full-Stack Development")
            res = start_workflow(c, wf, "My App Project", source="gui")
            self.assertEqual(len(res["tasks"]), 8)
            roles = [t["role"] for t in res["tasks"]]
            self.assertLess(roles.index("Spec/Planner"), roles.index("Frontend"))
            self.assertLess(roles.index("Backend/API"), roles.index("Database"))
            self.assertLess(roles.index("Database"), roles.index("Testing/QA"))
            folder = Path(res["project"]["folder"])
            self.assertTrue((folder / "workflow.json").exists())
            inst = json.loads((folder / "workflow.json").read_text())
            self.assertEqual(len(inst["roles"]), 8)
            self.assertTrue(all(r["job"] for r in inst["roles"]))

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.coord = make_coord(self.tmp.name)
        self.server = make_server(self.coord, port=0)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True); self.thread.start()
        self.token = ensure_token(self.coord.root)
    def tearDown(self):
        self.server.shutdown(); self.tmp.cleanup()
    def req(self, path, method="GET", data=None, auth=True):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", method=method,
            data=json.dumps(data).encode() if data is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {self.token}"} if auth else {})})
        try:
            with urllib.request.urlopen(r) as resp: return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
    def test_auth_required(self):
        self.assertEqual(self.req("/status", auth=False)[0], 401)
    def test_endpoints_and_parity_with_gui(self):
        self.assertEqual(self.req("/status")[1]["apps"], 2)
        self.assertEqual(len(self.req("/apps")[1]), 2)
        self.assertGreaterEqual(len(self.req("/compartments")[1]), 2)
        code, api_task = self.req("/tasks", "POST", {"text": "dev tool build"})
        self.assertEqual(code, 201)
        gui_task = self.coord.queue_task("dev tool build", source="gui")
        self.assertEqual(sorted(api_task.keys()), sorted(gui_task.keys()))
        for f in TASK_FIELDS: self.assertIn(f, api_task)
        self.assertEqual([t["id"] for t in self.req("/tasks")[1]],
                         [t["id"] for t in self.coord.list_tasks()])
    def test_workflow_start_parity(self):
        code, names = self.req("/workflows")
        self.assertEqual(code, 200); self.assertIn("Full-Stack Development", [w["name"] for w in names])
        code, res = self.req("/workflows/Full-Stack%20Development/start", "POST", {"project": "Api Project"})
        self.assertEqual(code, 201); self.assertEqual(len(res["tasks"]), 8)
        # GUI path produces the same record shape
        from pc_coordinator.workflows import start_workflow, list_workflows
        wf = next(w for w in list_workflows(self.coord.root) if w["name"] == "Full-Stack Development")
        gui_res = start_workflow(self.coord, wf, "Gui Project", source="gui")
        self.assertEqual(sorted(res["tasks"][0].keys()), sorted(gui_res["tasks"][0].keys()))
        self.assertEqual([t["role"] for t in res["tasks"]], [t["role"] for t in gui_res["tasks"]])
    def test_token_perms(self):
        mode = oct((Path(self.coord.root) / "api_token").stat().st_mode)[-3:]
        self.assertEqual(mode, "600")

if __name__ == "__main__":
    unittest.main(verbosity=2)
