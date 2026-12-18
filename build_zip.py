#!/usr/bin/env python3
"""Build the release zip with correct stored modes:
0o100755 for .sh/.desktop, 0o100644 for everything else."""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "dist" / "pc-coordinator-v1.1.0.zip"
INCLUDE_DIRS = ["pc_coordinator", "workflows", "tests"]
INCLUDE_FILES = ["SPEC.md", "README.md", "BUILD-LOG.md", "install.sh", "run.sh",
                 "build_zip.py", "icon.svg", "PC-Coordinator.desktop", "Install-PC-Coordinator.desktop"]

def mode_for(name):
    return 0o100755 if name.endswith((".sh", ".desktop")) else 0o100644

def main():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    files = list(INCLUDE_FILES)
    for d in INCLUDE_DIRS:
        files += [str(p.relative_to(ROOT)) for p in sorted((ROOT / d).rglob("*"))
                  if p.is_file() and "__pycache__" not in str(p)]
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            info = zipfile.ZipInfo(f"pc-coordinator/{rel}")
            info.external_attr = mode_for(rel) << 16
            info.create_system = 3
            z.writestr(info, (ROOT / rel).read_bytes())
    print(f"Wrote {OUT} with {len(files)} files")

if __name__ == "__main__":
    main()
