"""Main Coordinator: on-disk task queue, routing, lifecycle, records, stop."""
import json, re, time, uuid
from pathlib import Path
from . import data_root
from .compartments import CompartmentStore, slug

TASK_FIELDS = ["id", "text", "project_id", "app_id", "lead", "status",
               "source", "created_at", "updated_at", "history", "result",
               "action", "execution", "manual", "brief", "gate_approved"]

def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")

def _atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)

class Coordinator:
    def __init__(self, root=None, apps=None):
        self.root = Path(root) if root else data_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self.tdir = self.root / "tasks"; self.tdir.mkdir(exist_ok=True)
        self.log_path = self.root / "task_log.jsonl"
        self.stop_path = self.root / "STOP"
        self.store = CompartmentStore(self.root)
        self.apps = apps or []
        self.registry_path = self.root / "registry.json"
        if not self.apps and self.registry_path.exists():
            try: self.apps = json.loads(self.registry_path.read_text())
            except (OSError, json.JSONDecodeError): pass

    # --- registry ---
    def set_apps(self, apps):
        self.apps = apps
        _atomic(self.registry_path, apps)

    # --- emergency stop: blocks new work, never kills running ---
    def set_stop(self, on):
        if on: self.stop_path.write_text("stop\n")
        elif self.stop_path.exists(): self.stop_path.unlink()
    def stopped(self):
        return self.stop_path.exists()

    # --- routing: keyword/category match to a project + app lead ---
    def route(self, text):
        words = set(re.findall(r"[a-z0-9]+", text.lower()))
        best_project, best_score = None, 0
        for c in self.store.list():
            if c["kind"] != "project": continue
            score = len(words & set(re.findall(r"[a-z0-9]+", c["name"].lower())))
            score += sum(2 for a in c["apps"] if slug(a) in words or a in words)
            if score > best_score: best_project, best_score = c, score
        best_app, best_ascore = None, 0
        for a in self.apps:
            score = len(words & set(re.findall(r"[a-z0-9]+", a["name"].lower())))
            if a["category"].lower() in words: score += 2
            if score > best_ascore: best_app, best_ascore = a, score
        if best_project and best_project["apps"]:
            pid = best_project["id"]
            app_id = next((a for a in best_project["apps"]
                           if best_app and a == best_app["id"]), best_project["apps"][0])
            return pid, app_id, f"app-lead:{app_id}"
        if best_app:
            return None, best_app["id"], f"app-lead:{best_app['id']}"
        if best_project:
            return best_project["id"], None, f"project-lead:{best_project['id']}"
        return None, None, "coordinator"

    # --- queue ---
    def queue_task(self, text, source="gui", action=None, manual=False, brief=""):
        if self.stopped():
            raise RuntimeError("Emergency Stop is on: new tasks are blocked")
        if not text.strip():
            raise ValueError("task text is empty")
        pid, app_id, lead = self.route(text)
        task = {"id": uuid.uuid4().hex[:12], "text": text.strip(), "project_id": pid,
                "app_id": app_id, "lead": lead, "status": "queued", "source": source,
                "created_at": _now(), "updated_at": _now(),
                "history": [["queued", _now()]], "result": "",
                "action": action, "execution": None, "manual": bool(manual),
                "brief": brief or "", "gate_approved": False}
        _atomic(self.tdir / f"{task['id']}.json", task)
        self._log(task)
        return task

    def _log(self, task):
        with open(self.log_path, "a") as fh:
            fh.write(json.dumps({k: task[k] for k in ("id", "status", "lead")}) + "\n")

    def get_task(self, tid):
        p = self.tdir / f"{tid}.json"
        return json.loads(p.read_text()) if p.exists() else None

    def list_tasks(self):
        out = []
        for p in self.tdir.glob("*.json"):
            try: out.append((p.stat().st_mtime_ns, json.loads(p.read_text())))
            except (OSError, json.JSONDecodeError): continue
        return [t for _, t in sorted(out, key=lambda x: x[0])]

    def _set_status(self, task, status, result=""):
        task["status"] = status; task["updated_at"] = _now()
        if result: task["result"] = result
        task["history"].append([status, _now()])
        _atomic(self.tdir / f"{task['id']}.json", task)
        self._log(task)
        return task

    def process_next(self):
        """Work the oldest queued task: write its work note into its compartment
        and mark it done. Real file work; does not launch apps in v1."""
        if self.stopped():
            return None
        queued = [t for t in self.list_tasks() if t["status"] == "queued"]
        if not queued: return None
        task = self._set_status(sorted(queued, key=lambda t: t["created_at"])[0], "running")
        try:
            cid = task["project_id"] or (slug(self._app_name(task["app_id"])) if task["app_id"] else "coordinator")
            folder = self.root / "compartments" / cid
            (folder / "work").mkdir(parents=True, exist_ok=True)
            (folder / "logs").mkdir(parents=True, exist_ok=True)
            note = folder / "work" / f"task-{task['id']}.txt"
            note.write_text(f"Task: {task['text']}\nLead: {task['lead']}\nRouted: {_now()}\n")
            with (folder / "logs" / "tasks.log").open("a") as fh:
                fh.write(f"{task['id']} done {_now()}\n")
            return self._set_status(task, "done", f"work note written: {note.name}")
        except OSError as e:
            return self._set_status(task, "failed", str(e))

    def _app_name(self, app_id):
        for a in self.apps:
            if a["id"] == app_id: return a["name"]
        return app_id or "coordinator"

    def status(self):
        tasks = self.list_tasks()
        return {"version": "1.1.0", "stopped": self.stopped(),
                "apps": len(self.apps), "compartments": len(self.store.list()),
                "tasks_total": len(tasks),
                "tasks_by_status": {s: sum(1 for t in tasks if t["status"] == s)
                                    for s in ("queued", "running", "done", "failed", "waiting_gate")}}

    # --- Records Keeper: dedupe exact log duplicates, flag gaps ---
    def records_keeper(self):
        removed, seen, kept = 0, set(), []
        if self.log_path.exists():
            for line in self.log_path.read_text().splitlines():
                if not line.strip(): continue
                if line in seen: removed += 1; continue
                seen.add(line); kept.append(line)
            tmp = self.log_path.with_suffix(".tmp")
            tmp.write_text("\n".join(kept) + ("\n" if kept else ""))
            tmp.replace(self.log_path)
        logged_ids = set()
        for line in kept:
            try: logged_ids.add(json.loads(line)["id"])
            except (ValueError, KeyError): continue
        gaps = [t["id"] for t in self.list_tasks() if t["id"] not in logged_ids]
        return {"duplicates_removed": removed, "entries": len(kept), "gaps": gaps}
