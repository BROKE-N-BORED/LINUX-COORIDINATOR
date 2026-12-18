#!/usr/bin/env python3
"""Backend/API step: scaffold the server, then run its smoke check
(start on an ephemeral port, GET /health, record the response, shut down).
Usage: backend_build.py <work_dir> [health_json]"""
import subprocess, sys
from pathlib import Path

def main():
    work = sys.argv[1]
    health = sys.argv[2] if len(sys.argv) > 2 else str(Path(work) / "backend" / "health-check.json")
    here = Path(__file__).resolve().parent
    r1 = subprocess.run([sys.executable, str(here / "backend_scaffold.py"), work])
    if r1.returncode != 0:
        return r1.returncode
    r2 = subprocess.run([sys.executable, str(here / "backend_smoke.py"), work, health])
    return r2.returncode

if __name__ == "__main__":
    sys.exit(main())
