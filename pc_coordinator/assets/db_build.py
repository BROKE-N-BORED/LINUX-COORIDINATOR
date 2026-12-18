#!/usr/bin/env python3
"""Build a SQLite database from a schema file and verify it with a real query.
Usage: db_build.py <schema.sql> <app.db> [verify_json]"""
import json, sqlite3, sys
from pathlib import Path

def main():
    schema_path, db_path = Path(sys.argv[1]), Path(sys.argv[2])
    verify_path = Path(sys.argv[3]) if len(sys.argv) > 3 else db_path.parent / "db-verify.json"
    if not schema_path.exists():
        print(f"schema missing: {schema_path}")
        return 1
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_path.read_text())
        conn.commit()
        tables = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    finally:
        conn.close()
    record = {"ok": bool(tables), "tables": tables, "db": str(db_path)}
    verify_path.write_text(json.dumps(record, indent=2))
    print(f"database built: {record}")
    return 0 if tables else 1

if __name__ == "__main__":
    sys.exit(main())
