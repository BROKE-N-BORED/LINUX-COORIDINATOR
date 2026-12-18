"""Workflows: first-class packs. Each step is one role with a plain-words job,
inputs, outputs/handoff, apps matched generically from the registry, an
optional gate, and core crew roles under it. Engine is generic: any pack
plugs in the same way."""
import json
from pathlib import Path
from .compartments import slug

REQUIRED_ROLE_FIELDS = ["role", "job", "inputs", "outputs", "handoff_to", "apps", "gate", "crew"]

def validate_workflow(wf):
    errors = []
    if not wf.get("name"): errors.append("missing name")
    if not wf.get("purpose"): errors.append("missing purpose")
    steps = wf.get("steps")
    if not isinstance(steps, list) or not steps:
        errors.append("missing steps"); return errors
    seen = set()
    for i, s in enumerate(steps):
        for f in REQUIRED_ROLE_FIELDS:
            if f not in s or s[f] in ("", None):
                errors.append(f"step {i} ({s.get('role','?')}): missing {f}")
        if s.get("role") in seen: errors.append(f"duplicate role {s.get('role')}")
        seen.add(s.get("role"))
        if not isinstance(s.get("depends_on", []), list):
            errors.append(f"step {i}: depends_on must be a list")
        for d in s.get("depends_on", []):
            if d not in {x.get('role') for x in steps}:
                errors.append(f"step {i}: unknown dependency {d}")
        act = s.get("action")
        if act is not None:
            from .runner import ACTION_TYPES
            if not isinstance(act, dict) or act.get("type") not in ACTION_TYPES:
                errors.append(f"step {i}: action type must be one of {ACTION_TYPES}")
            elif act["type"] == "run_command" and not (
                    isinstance(act.get("argv"), list) and act["argv"]):
                errors.append(f"step {i}: run_command action needs a non-empty argv list")
            elif act["type"] == "write_file" and not act.get("path"):
                errors.append(f"step {i}: write_file action needs a path")
    return errors

def load_workflow(path):
    wf = json.loads(Path(path).read_text())
    errs = validate_workflow(wf)
    if errs: raise ValueError("; ".join(errs))
    return wf

def builtin_packs_dir():
    return Path(__file__).resolve().parent.parent / "workflows"

def user_packs_dir(root):
    d = Path(root) / "workflows"; d.mkdir(parents=True, exist_ok=True); return d

def list_workflows(root):
    out, seen = [], set()
    for d in (user_packs_dir(root), builtin_packs_dir()):
        if d.is_dir():
            for p in sorted(d.glob("*.json")):
                try:
                    wf = load_workflow(p)
                    if wf["name"] not in seen:
                        seen.add(wf["name"]); wf["_file"] = str(p); out.append(wf)
                except (ValueError, OSError, json.JSONDecodeError):
                    continue
    return out

def match_apps(step, apps):
    """Match a step's generic app slots (categories / keywords) to registry apps."""
    matched = []
    for slot in step.get("apps", []):
        slot_l = str(slot).lower()
        hit = next((a for a in apps if a["category"].lower() == slot_l), None) or \
              next((a for a in apps if slot_l in a["name"].lower() or slot_l in a.get("exec","").lower()), None)
        if hit and hit["id"] not in matched: matched.append(hit["id"])
    return matched

def start_workflow(coord, wf, project_name, source="gui", brief=""):
    """Instantiate: create the project compartment pre-wired with roles+apps,
    then queue one task per step in dependency (topological) order. Each task
    carries its step's action (if any) and the project brief; steps without
    an action are manual tasks."""
    if coord.stopped():
        raise RuntimeError("Emergency Stop is on: new tasks are blocked")
    all_apps, role_records = [], []
    for s in wf["steps"]:
        m = match_apps(s, coord.apps)
        for a in m:
            if a not in all_apps: all_apps.append(a)
        role_records.append({"role": s["role"], "job": s["job"], "inputs": s["inputs"],
                             "outputs": s["outputs"], "handoff_to": s["handoff_to"],
                             "apps": m, "app_slots": s["apps"], "gate": s["gate"], "crew": s["crew"],
                             "action": s.get("action")})
    cfg = coord.store.create(project_name, kind="project", apps=all_apps)
    folder = Path(cfg["folder"])
    wf_inst = {"workflow": wf["name"], "purpose": wf["purpose"], "roles": role_records,
               "project_id": cfg["id"], "brief": brief or ""}
    (folder / "workflow.json").write_text(json.dumps(wf_inst, indent=2))
    # topological order by depends_on, stable in pack order
    ordered, done, remaining = [], set(), list(wf["steps"])
    while remaining:
        progressed = False
        for s in list(remaining):
            if all(d in done for d in s.get("depends_on", [])):
                ordered.append(s); done.add(s["role"]); remaining.remove(s); progressed = True
        if not progressed: raise ValueError("workflow has a dependency cycle")
    tasks = []
    for s in ordered:
        t = coord.queue_task(f"[{wf['name']}] {s['role']}: {s['job']}", source=source,
                             action=s.get("action"), manual=not s.get("action"),
                             brief=brief or "")
        t["workflow"] = wf["name"]; t["role"] = s["role"]
        t["depends_on_roles"] = s.get("depends_on", [])
        t["gate"] = s["gate"]; t["project_id"] = cfg["id"]
        m = match_apps(s, coord.apps)
        if m: t["app_id"] = m[0]; t["lead"] = f"app-lead:{m[0]}"
        from .coordinator import _atomic
        _atomic(coord.tdir / f"{t['id']}.json", t)
        tasks.append(t)
    return {"project": cfg, "workflow": wf_inst, "tasks": tasks}
