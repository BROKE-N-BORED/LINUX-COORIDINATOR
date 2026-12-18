#!/usr/bin/env python3
"""Testing/QA: frontend file checks + backend smoke check + database check.
Usage: qa_check.py <work_dir> [results_json]. Exit code decides pass/fail."""
import json, sqlite3, subprocess, sys
from pathlib import Path

def main():
    work = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else work / "qa-results.json"
    checks = {}
    for rel in ("frontend/index.html", "frontend/styles.css", "frontend/app.js",
                "backend/server.py"):
        p = work / rel
        checks[rel] = bool(p.exists() and p.stat().st_size > 0)
    smoke = Path(__file__).resolve().parent / "backend_smoke.py"
    r = subprocess.run([sys.executable, str(smoke), str(work)], capture_output=True, text=True)
    checks["backend_health"] = r.returncode == 0
    db = work / "data" / "app.db"
    db_ok = False
    if db.exists():
        try:
            conn = sqlite3.connect(db)
            db_ok = bool(conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall())
            conn.close()
        except sqlite3.Error:
            db_ok = False
    checks["database"] = db_ok
    record = {"ok": all(checks.values()), "checks": checks}
    out.write_text(json.dumps(record, indent=2))
    print(f"QA {'passed' if record['ok'] else 'FAILED'}: {record}")
    return 0 if record["ok"] else 1

if __name__ == "__main__":
    sys.exit(main())
