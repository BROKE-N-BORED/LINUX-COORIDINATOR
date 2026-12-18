#!/usr/bin/env python3
"""Build/Release: package the project work/ folder into dist/app-package.zip
with correct stored modes, plus a sha256 checksum file.
Usage: package_build.py <work_dir>"""
import hashlib, sys, zipfile
from pathlib import Path

def main():
    work = Path(sys.argv[1])
    dist = work / "dist"
    dist.mkdir(parents=True, exist_ok=True)
    out = dist / "app-package.zip"
    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(work.rglob("*")):
            if not p.is_file() or dist in p.parents or "__pycache__" in str(p):
                continue
            rel = str(p.relative_to(work))
            info = zipfile.ZipInfo(rel)
            info.external_attr = (0o100755 if rel.endswith(".sh") else 0o100644) << 16
            info.create_system = 3
            z.writestr(info, p.read_bytes())
            count += 1
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    (dist / "app-package.zip.sha256").write_text(f"{digest}  app-package.zip\n")
    print(f"packaged {count} files into dist/app-package.zip sha256={digest}")
    return 0

if __name__ == "__main__":
    sys.exit(main())
