import argparse, sys
from .coordinator import Coordinator

def main():
    p = argparse.ArgumentParser(prog="pc-coordinator")
    p.add_argument("--headless", action="store_true", help="run the localhost API, no window")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--scan", action="store_true", help="discover apps, build registry and app compartments, then exit")
    args = p.parse_args()
    coord = Coordinator()
    if args.scan or (not args.headless and not coord.apps):
        from .discovery import discover
        apps = discover()
        coord.set_apps(apps)
        coord.store.ensure_app_compartments(apps)
        print(f"Discovered {len(apps)} apps")
        if args.scan: return 0
    if args.headless:
        from .headless import serve
        serve(coord.root, port=args.port)
        return 0
    from .gui import main as gui_main
    return gui_main(coord)

if __name__ == "__main__":
    sys.exit(main())
