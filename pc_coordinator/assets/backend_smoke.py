#!/usr/bin/env python3
"""Smoke check: start backend/server.py on an ephemeral localhost port,
GET its /health endpoint, record the real response, shut it down.
Usage: backend_smoke.py <work_dir> [result_json]"""
import json, os, socket, subprocess, sys, time, urllib.request
from pathlib import Path

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port

def main():
    work = Path(sys.argv[1])
    result_path = Path(sys.argv[2]) if len(sys.argv) > 2 else work / "backend" / "health-check.json"
    server = work / "backend" / "server.py"
    if not server.exists():
        print("backend/server.py missing")
        return 1
    port = free_port()
    env = dict(os.environ, PORT=str(port))
    proc = subprocess.Popen([sys.executable, str(server)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        response, last_err = None, None
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                    response = {"http_status": r.status, "body": json.loads(r.read())}
                break
            except Exception as e:  # server not up yet
                last_err = str(e)
                if proc.poll() is not None:
                    break
                time.sleep(0.2)
        ok = bool(response) and response["http_status"] == 200 \
            and response["body"].get("status") == "ok"
        record = {"ok": ok, "port": port, "response": response, "error": None if ok else last_err}
        result_path.parent.mkdir(parents=True, exist_ok=True)
        result_path.write_text(json.dumps(record, indent=2))
        print(f"health check {'ok' if ok else 'FAILED'}: {record}")
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill(); proc.wait()

if __name__ == "__main__":
    sys.exit(main())
