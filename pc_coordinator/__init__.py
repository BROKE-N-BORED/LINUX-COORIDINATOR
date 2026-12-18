"""PC Coordinator."""
__version__ = "1.1.0"

def data_root():
    import os
    from pathlib import Path
    env = os.environ.get("PC_COORD_DATA")
    return Path(env).expanduser() if env else Path.home() / ".local" / "share" / "pc-coordinator"
