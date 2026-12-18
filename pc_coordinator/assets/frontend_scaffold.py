#!/usr/bin/env python3
"""Scaffold a real static frontend into <work>/frontend/."""
import sys
from pathlib import Path

INDEX = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Project</title>
<link rel="stylesheet" href="styles.css">
</head>
<body>
<main>
<h1>Project</h1>
<p id="status">Loading…</p>
</main>
<script src="app.js"></script>
</body>
</html>
"""

CSS = """body { font-family: system-ui, sans-serif; margin: 2rem; background: #16181d; color: #eef1f6; }
main { max-width: 44rem; margin: auto; }
#status { padding: 1rem; border: 1px solid #3a3f4a; border-radius: 8px; }
"""

JS = """fetch("http://127.0.0.1:8000/health")
  .then(r => r.json())
  .then(d => { document.getElementById("status").textContent = "Backend: " + d.status; })
  .catch(() => { document.getElementById("status").textContent = "Backend not reachable yet."; });
"""

def main():
    work = Path(sys.argv[1])
    out = work / "frontend"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(INDEX)
    (out / "styles.css").write_text(CSS)
    (out / "app.js").write_text(JS)
    print("created frontend/index.html, frontend/styles.css, frontend/app.js")
    return 0

if __name__ == "__main__":
    sys.exit(main())
