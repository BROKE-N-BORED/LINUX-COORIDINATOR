#!/usr/bin/env python3
"""Scaffold a working stdlib-only Python HTTP API server into <work>/backend/."""
import sys
from pathlib import Path

SERVER = '''#!/usr/bin/env python3
"""Backend API server: standard library only. GET /health and GET /."""
import json, os
from http.server import BaseHTTPRequestHandler, HTTPServer

class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def do_GET(self):
        if self.path == "/health":
            self._send(200, {"status": "ok", "service": "backend"})
        elif self.path == "/":
            self._send(200, {"service": "backend", "endpoints": ["/health"]})
        else:
            self._send(404, {"error": "not found"})
    def log_message(self, *args):
        pass

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
'''

def main():
    work = Path(sys.argv[1])
    out = work / "backend"
    out.mkdir(parents=True, exist_ok=True)
    (out / "server.py").write_text(SERVER)
    print("created backend/server.py")
    return 0

if __name__ == "__main__":
    sys.exit(main())
