"""Compartments: one folder per project and per app. Folders + config only."""
import json, re
from pathlib import Path
from . import data_root

def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-") or "item"

def _atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2))
    tmp.replace(path)

class CompartmentStore:
    def __init__(self, root=None):
        self.root = Path(root) if root else data_root()
        self.cdir = self.root / "compartments"
        self.cdir.mkdir(parents=True, exist_ok=True)

    def create(self, name, kind="project", apps=None, launch=""):
        cid = slug(name)
        folder = self.cdir / cid
        (folder / "logs").mkdir(parents=True, exist_ok=True)
        (folder / "work").mkdir(parents=True, exist_ok=True)
        cfg_path = folder / "config.json"
        if cfg_path.exists():
            cfg = json.loads(cfg_path.read_text())
        else:
            cfg = {"id": cid, "name": name, "kind": kind, "apps": list(apps or []),
                   "launch_template": launch, "status": "idle", "folder": str(folder)}
            _atomic(cfg_path, cfg)
        return cfg

    def ensure_app_compartments(self, apps):
        return [self.create(a["name"], kind="app", apps=[a["id"]], launch=a.get("exec", "")) for a in apps]

    def add_app(self, compartment_id, app_id):
        cfg = self.get(compartment_id)
        if cfg is None:
            raise KeyError(compartment_id)
        if app_id not in cfg["apps"]:
            cfg["apps"].append(app_id)
            _atomic(self.cdir / compartment_id / "config.json", cfg)
        return cfg

    def get(self, cid):
        p = self.cdir / cid / "config.json"
        return json.loads(p.read_text()) if p.exists() else None

    def list(self):
        out = []
        for p in sorted(self.cdir.glob("*/config.json")):
            try: out.append(json.loads(p.read_text()))
            except (OSError, json.JSONDecodeError): continue
        return out
