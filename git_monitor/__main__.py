"""Source-mode entry point for the public release candidate."""
import argparse
import os
from pathlib import Path
import sys
import tkinter as tk
from . import theme

from .config import default_directory, load
from .ui import MonitorWindow
from .windows import Singleton, set_application_id, enable_dpi_awareness


def main(argv=None):
    parser = argparse.ArgumentParser(description="Git Monitor")
    parser.add_argument("--config-dir", type=Path, default=default_directory())
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("This release candidate targets Windows.")
    with Singleton() as acquired:
        if not acquired:
            return 0
        set_application_id()
        enable_dpi_awareness()
        root = tk.Tk()
        root.withdraw()
        try:
            settings = load(args.config_dir)
        except (OSError, ValueError) as exc:
            theme.apply(root)
            theme.notice(root, "Settings not loaded", f"Settings could not be loaded: {exc}")
            root.destroy()
            return 1
        app = None
        try:
            app = MonitorWindow(root, args.config_dir, settings)
            if settings.repositories:
                root.deiconify()
            root.mainloop()
        finally:
            if app is not None:
                app.close()
            else:
                root.destroy()
    return 0


if __name__ == "__main__":
    sys.exit(main())
