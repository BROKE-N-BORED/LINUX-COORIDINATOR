"""Read-only discovery of installed apps. Never launches anything."""
import os, re
from pathlib import Path

CATEGORY_MAP = {
    "AudioVideo": "Media", "Audio": "Media", "Video": "Media", "Graphics": "Graphics",
    "Development": "Development", "IDE": "Development", "Office": "Office",
    "Network": "Internet", "WebBrowser": "Internet", "Email": "Internet",
    "Game": "Games", "Utility": "Utilities", "System": "System",
    "Settings": "System", "Education": "Education", "Science": "Education",
    "FileManager": "Utilities", "TerminalEmulator": "System", "TextEditor": "Office",
}

def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "app"

def parse_desktop(path):
    """Parse one .desktop file. Returns dict or None if not a visible app."""
    try:
        text = Path(path).read_text(errors="replace")
    except OSError:
        return None
    fields, in_entry = {}, False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_entry = line == "[Desktop Entry]"
            continue
        if in_entry and "=" in line:
            k, v = line.split("=", 1)
            fields.setdefault(k.strip(), v.strip())
    if fields.get("Type") != "Application" or not fields.get("Name"):
        return None
    if fields.get("NoDisplay", "").lower() == "true" or fields.get("Hidden", "").lower() == "true":
        return None
    cats_raw = [c for c in fields.get("Categories", "").split(";") if c]
    category = "Other"
    for c in cats_raw:
        if c in CATEGORY_MAP:
            category = CATEGORY_MAP[c]; break
    exec_cmd = re.sub(r"%[a-zA-Z]", "", fields.get("Exec", "")).strip()
    return {"id": slug(fields["Name"]), "name": fields["Name"], "exec": exec_cmd,
            "icon": fields.get("Icon", ""), "category": category,
            "categories_raw": cats_raw, "source": str(path), "kind": "desktop"}

def default_desktop_dirs():
    home = Path.home()
    return [Path("/usr/share/applications"), home / ".local/share/applications",
            home / ".local/share/flatpak/exports/share/applications",
            Path("/var/lib/flatpak/exports/share/applications")]

def discover(desktop_dirs=None, path_dirs=None, include_path=True):
    apps, seen = {}, set()
    for d in (desktop_dirs if desktop_dirs is not None else default_desktop_dirs()):
        d = Path(d)
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.desktop")):
            app = parse_desktop(f)
            if app and app["id"] not in seen:
                seen.add(app["id"]); apps[app["id"]] = app
    if include_path:
        dirs = path_dirs if path_dirs is not None else os.environ.get("PATH", "").split(os.pathsep)
        for d in dirs:
            d = Path(d)
            if not d.is_dir():
                continue
            for f in sorted(d.iterdir()):
                try:
                    if f.is_file() and os.access(f, os.X_OK) and slug(f.name) not in seen:
                        seen.add(slug(f.name))
                        apps[slug(f.name)] = {"id": slug(f.name), "name": f.name, "exec": str(f),
                            "icon": "", "category": "Utilities", "categories_raw": [],
                            "source": str(f), "kind": "path"}
                except OSError:
                    continue
    return [apps[k] for k in sorted(apps)]

def grouped(apps):
    out = {}
    for a in apps:
        out.setdefault(a["category"], []).append(a)
    return out
