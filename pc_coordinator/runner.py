"""Execution engine (v1.1): runs queued workflow steps for real.

Action types a workflow step may declare:
- run_command: argv list (no shell), cwd = compartment work/, stdout+stderr
  captured to the compartment logs, exit code recorded. Non-zero = failed,
  the workflow halts at that step (later steps stay queued).
- launch_app: launch a real installed app from the registry, cwd = work/,
  process tracked in the per-compartment process table. The step completes
  when the process is confirmed running. It can be stopped from GUI or API.
  NOTE: launch_app starts the app; it does not drive the app's internal UI.
- write_file: write defined content into work/ (from the pack / task input).
- gate: pauses until the user approves (GUI button or API approve endpoint).

Steps with no action are manual tasks: the runner never touches them and
never marks them done. Emergency Stop blocks starting new executions; it
does not kill running processes.
"""
import json, os, shlex, signal, subprocess, sys, time
from pathlib import Path
from .coordinator import _now, _atomic

ACTION_TYPES = ("run_command", "launch_app", "write_file", "gate")

def _group_members(pgid):
    """Live (non-zombie) pids in a process group, read from /proc."""
    out = []
    proc = Path("/proc")
    if not proc.is_dir():
        return out
    for d in proc.iterdir():
        if not d.name.isdigit():
            continue
        try:
            stat = (d / "stat").read_text().rsplit(") ", 1)[1].split()
            # fields after comm: state, ppid, pgrp
            if int(stat[2]) == pgid and stat[0] != "Z":
                out.append(int(d.name))
        except (OSError, ValueError, IndexError):
            continue
    return out

class ProcessManager:
    """Process table: one JSON file per root, records carry the compartment
    (project) id, so the table is per-compartment by filter and shared by
    GUI and API identically."""
    def __init__(self, root):
        self.root = Path(root)
        self.path = self.root / "processes.json"
        self.handles = {}  # pid -> Popen, for processes launched by this process

    def _load(self):
        if self.path.exists():
            try:
                return json.loads(self.path.read_text())
            except (OSError, json.JSONDecodeError):
                return []
        return []

    def _save(self, records):
        _atomic(self.path, records)

    def register(self, pid, pgid, project_id, app_id, exec_str, task_id, log_path):
        records = self._load()
        rec = {"pid": pid, "pgid": pgid, "project_id": project_id, "app_id": app_id,
               "exec": exec_str, "task_id": task_id, "log_path": str(log_path),
               "started_at": _now(), "stopped_at": "", "status": "running"}
        records.append(rec)
        self._save(records)
        return rec

    def list(self, project_id=None):
        records = self._load()
        changed = False
        for r in records:
            if r["status"] == "running" and not self.is_alive(r):
                r["status"] = "exited"; changed = True
        if changed:
            self._save(records)
        if project_id:
            records = [r for r in records if r["project_id"] == project_id]
        return records

    def get(self, pid):
        for r in self._load():
            if r["pid"] == pid:
                return r
        return None

    def is_alive(self, rec):
        handle = self.handles.get(rec["pid"])
        if handle is not None and handle.poll() is None:
            return True
        return bool(_group_members(rec["pgid"]))

    def stop(self, pid, timeout=5.0):
        """Clean terminate of the whole process group, kill on timeout."""
        records = self._load()
        rec = next((r for r in records if r["pid"] == pid), None)
        if rec is None:
            raise KeyError(f"no process {pid}")
        pgid = rec["pgid"]
        handle = self.handles.get(pid)
        if handle is not None and handle.poll() is None:
            handle.terminate()
        else:
            try:
                os.killpg(pgid, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        deadline = time.time() + timeout
        while time.time() < deadline:
            if handle is not None:
                handle.poll()
            if not _group_members(pgid):
                break
            time.sleep(0.1)
        if _group_members(pgid):
            try:
                os.killpg(pgid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            deadline = time.time() + 3
            while time.time() < deadline and _group_members(pgid):
                if handle is not None:
                    handle.poll()
                time.sleep(0.1)
        if handle is not None:
            try:
                handle.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            self.handles.pop(pid, None)
        rec["status"] = "stopped" if not _group_members(pgid) else "running"
        rec["stopped_at"] = _now()
        self._save(records)
        return rec

class Runner:
    def __init__(self, coord):
        self.coord = coord
        self.processes = ProcessManager(coord.root)

    # ---------- helpers ----------
    def _compartment(self, task):
        cid = task.get("project_id") or "coordinator"
        folder = self.coord.root / "compartments" / cid
        (folder / "work").mkdir(parents=True, exist_ok=True)
        (folder / "logs").mkdir(parents=True, exist_ok=True)
        return cid, folder

    def _save(self, task):
        _atomic(self.coord.tdir / f"{task['id']}.json", task)
        self.coord._log(task)

    def _resolve(self, value, ctx):
        if not isinstance(value, str):
            return value
        out = value
        for key in ("python", "work", "root", "project_id", "brief", "project_name", "workflow"):
            out = out.replace("{" + key + "}", str(ctx.get(key, "")))
        if out.startswith("{asset:") and out.endswith("}"):
            name = out[len("{asset:"):-1]
            return str(Path(__file__).resolve().parent / "assets" / name)
        return out

    def _deps_done(self, task, tasks):
        for role in task.get("depends_on_roles", []):
            deps = [t for t in tasks if t.get("role") == role
                    and t.get("project_id") == task.get("project_id")]
            if not deps or any(t["status"] != "done" for t in deps):
                return False
        return True

    # ---------- approval / gates ----------
    def approve_task(self, tid):
        task = self.coord.get_task(tid)
        if task is None:
            raise KeyError(tid)
        if task["status"] != "waiting_gate":
            raise ValueError(f"task {tid} is not waiting for approval (status: {task['status']})")
        action = task.get("action") or {}
        task["gate_approved"] = True
        if action.get("type") == "gate":
            task["execution"] = {**(task.get("execution") or {}),
                                 "finished_at": _now(), "result": "approved"}
            self.coord._set_status(task, "done", "gate approved")
        else:
            self.coord._set_status(task, "queued", "gate approved")
        return self.coord.get_task(tid)

    # ---------- action executors ----------
    def _exec_write_file(self, task, action, folder, ctx):
        rel = self._resolve(str(action.get("path", "")), ctx)
        if not rel:
            raise ValueError("write_file action needs a path")
        target = (folder / "work" / rel).resolve()
        if not str(target).startswith(str((folder / "work").resolve())):
            raise ValueError("write_file path escapes the compartment work folder")
        if "content" in action:
            content = action["content"]
        elif action.get("content_from") == "brief":
            content = task.get("brief") or ""
        elif "content_template" in action:
            content = action["content_template"]
        else:
            raise ValueError("write_file action needs content, content_template, or content_from")
        content = self._resolve(str(content), ctx)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
        return 0, "", f"wrote {rel} ({len(content)} bytes)"

    def _exec_run_command(self, task, action, folder, ctx):
        argv = [self._resolve(str(a), ctx) for a in action.get("argv", [])]
        if not argv:
            raise ValueError("run_command action needs a non-empty argv list")
        for rel, content in (action.get("inputs") or {}).items():
            p = (folder / "work" / rel).resolve()
            if not str(p).startswith(str((folder / "work").resolve())):
                raise ValueError("run_command input path escapes the compartment work folder")
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(self._resolve(str(content), ctx))
        log_path = folder / "logs" / f"task-{task['id']}.log"
        timeout = action.get("timeout", 300)
        with open(log_path, "w") as log:
            log.write(f"$ {' '.join(argv)}\ncwd: {folder / 'work'}\n---\n")
            log.flush()
            proc = subprocess.Popen(argv, cwd=folder / "work", stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
            try:
                code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill(); proc.wait()
                log.write(f"\n---\ntimed out after {timeout}s\n")
                return 124, str(log_path), f"timed out after {timeout}s"
        return code, str(log_path), f"exit code {code}; log: {log_path.name}"

    def _exec_launch_app(self, task, action, folder, ctx):
        app_id = action.get("app_id") or task.get("app_id")
        app = next((a for a in self.coord.apps if a["id"] == app_id), None)
        if app is None:
            raise ValueError(f"launch_app: app {app_id!r} not in the registry")
        exec_str = app.get("exec", "")
        argv = [self._resolve(a, ctx) for a in shlex.split(exec_str)]
        argv += [self._resolve(str(a), ctx) for a in action.get("args", [])]
        if not argv:
            raise ValueError("launch_app: app has an empty Exec")
        log_path = folder / "logs" / f"task-{task['id']}-app.log"
        with open(log_path, "w") as log:
            proc = subprocess.Popen(argv, cwd=folder / "work", stdout=log,
                                    stderr=subprocess.STDOUT, start_new_session=True)
        self.processes.handles[proc.pid] = proc
        rec = self.processes.register(proc.pid, proc.pid, task.get("project_id"),
                                      app_id, exec_str, task["id"], log_path)
        # confirm running: leader alive, or its process group has live members
        deadline = time.time() + 10
        while time.time() < deadline:
            if proc.poll() is None or _group_members(proc.pid):
                return 0, str(log_path), f"launched {app['name']} (pid {proc.pid})", proc.pid
            time.sleep(0.2)
        raise RuntimeError(f"launched process {proc.pid} exited immediately; see {log_path.name}")

    # ---------- one step ----------
    def execute_task(self, task):
        cid, folder = self._compartment(task)
        action = task.get("action") or {}
        atype = action.get("type")
        ctx = {"python": sys.executable, "work": str(folder / "work"),
               "root": str(self.coord.root), "project_id": task.get("project_id") or "",
               "brief": task.get("brief") or "",
               "project_name": (self.coord.store.get(task.get("project_id") or "") or {}).get("name", ""),
               "workflow": task.get("workflow", "")}
        task = self.coord._set_status(task, "running")
        ex = {"action_type": atype, "started_at": _now(), "attempts": 0,
              "exit_code": None, "log_path": "", "pid": None}
        task["execution"] = ex
        self._save(task)
        retries = 1 if int(action.get("retry", 0) or 0) >= 1 else 0
        while True:
            ex["attempts"] += 1
            try:
                if atype == "write_file":
                    code, log_path, result = self._exec_write_file(task, action, folder, ctx)
                elif atype == "run_command":
                    code, log_path, result = self._exec_run_command(task, action, folder, ctx)
                elif atype == "launch_app":
                    code, log_path, result, pid = self._exec_launch_app(task, action, folder, ctx)
                    ex["pid"] = pid
                elif atype == "gate":
                    ex["finished_at"] = _now()
                    task["execution"] = ex; self._save(task)
                    return self.coord._set_status(task, "waiting_gate",
                                                  action.get("message", "waiting for approval"))
                else:
                    raise ValueError(f"unknown action type {atype!r}")
                ex.update({"exit_code": code, "log_path": log_path, "finished_at": _now()})
                task["execution"] = ex
                if code == 0:
                    return self.coord._set_status(task, "done", result)
                if ex["attempts"] <= retries:
                    continue
                self._save(task)
                return self.coord._set_status(task, "failed", result)
            except (ValueError, RuntimeError, OSError) as e:
                ex.update({"exit_code": None, "finished_at": _now()})
                task["execution"] = ex
                if ex["attempts"] <= retries:
                    continue
                self._save(task)
                return self.coord._set_status(task, "failed", str(e))

    # ---------- project run ----------
    def run_project(self, project_id):
        """Execute queued steps for one project in dependency order.
        Returns a summary; halts the workflow at a failed step, a gate,
        or Emergency Stop. Manual steps are left queued, untouched."""
        summary = {"project_id": project_id, "executed": [], "failed": None,
                   "waiting_gate": [], "manual_skipped": [], "stopped": False}
        considered_manual = set()
        while True:
            if self.coord.stopped():
                summary["stopped"] = True
                break
            tasks = self.coord.list_tasks()
            mine = [t for t in tasks if t.get("project_id") == project_id]
            eligible = [t for t in sorted(mine, key=lambda t: t["created_at"])
                        if t["status"] == "queued" and self._deps_done(t, tasks)]
            nxt = None
            for t in eligible:
                if t["id"] in considered_manual:
                    continue
                if t.get("manual") or not t.get("action"):
                    considered_manual.add(t["id"])
                    summary["manual_skipped"].append(t["id"])
                    continue
                nxt = t
                break
            if nxt is None:
                break
            gate = nxt.get("gate")
            if (gate not in (None, "", "none") or (nxt.get("action") or {}).get("type") == "gate") \
                    and not nxt.get("gate_approved"):
                done_task = self.execute_task(nxt) if (nxt.get("action") or {}).get("type") == "gate" \
                    else self.coord._set_status(nxt, "waiting_gate", f"gate: {gate}")
                summary["waiting_gate"].append(done_task["id"])
                if (nxt.get("action") or {}).get("type") != "gate":
                    # a gated real step waits; other independent steps may still run
                    continue
                continue
            result = self.execute_task(nxt)
            summary["executed"].append({"id": result["id"], "role": result.get("role"),
                                        "status": result["status"],
                                        "exit_code": (result.get("execution") or {}).get("exit_code")})
            if result["status"] == "failed":
                summary["failed"] = result["id"]
                break
            if result["status"] == "waiting_gate":
                summary["waiting_gate"].append(result["id"])
        return summary
