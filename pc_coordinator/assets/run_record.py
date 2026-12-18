#!/usr/bin/env python3
"""Records Keeper: compile the run record for one project from the shared
on-disk task records. Deduped by task id. Writes <work>/RUN-RECORD.md.
Usage: run_record.py <data_root> <project_id> <work_dir>"""
import json, sys
from pathlib import Path

def main():
    root, project_id, work = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    tasks, seen = [], set()
    for p in sorted((root / "tasks").glob("*.json")):
        try:
            t = json.loads(p.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        if t.get("project_id") == project_id and t["id"] not in seen:
            seen.add(t["id"]); tasks.append(t)
    tasks.sort(key=lambda t: t.get("created_at", ""))
    workflow = next((t.get("workflow") for t in tasks if t.get("workflow")), "")
    lines = [f"# Run Record — {project_id}", ""]
    if workflow:
        lines += [f"Workflow: {workflow}", ""]
    for t in tasks:
        ex = t.get("execution") or {}
        lines += [f"## {t.get('role') or t.get('lead') or 'task'} — {t['status']}",
                  f"- Task: {t['id']}",
                  f"- Job: {t['text']}",
                  f"- Started: {ex.get('started_at') or '—'}",
                  f"- Finished: {ex.get('finished_at') or '—'}",
                  f"- Exit code: {ex.get('exit_code') if ex.get('exit_code') is not None else '—'}",
                  f"- Log: {ex.get('log_path') or '—'}",
                  f"- Result: {t.get('result') or '—'}", ""]
    out = work / "RUN-RECORD.md"
    out.write_text("\n".join(lines))
    print(f"run record written: {out} ({len(tasks)} tasks)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
