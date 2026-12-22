"""Shared Purge City Projects palette for Tk, icons and native Setup."""
from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

COLORS = {
    "Background": "#170A28", "Panel": "#482960", "PanelAlt": "#512C70",
    "Outline": "#B8F27A", "Accent": "#F39ACD", "Hover": "#8F3D77",
    "Pressed": "#713258", "Text": "#FFFFFF", "Selection": "#83346C",
    "Muted": "#DDCBE6", "Disabled": "#352045",
    "Idle": "#B8F27A", "Busy": "#FF777F", "Offline": "#BDB3C7",
}
STATUS = {"IDLE": COLORS["Idle"], "BUSY": COLORS["Busy"],
          "OFFLINE": COLORS["Offline"], "UNKNOWN": COLORS["Offline"]}
PUBLISHER = "PURGE CITY PROJECTS"
FONT = "Segoe UI"


def rgb(color):
    return tuple(int(color[i:i+2], 16) for i in (1, 3, 5))


def contrast(a, b):
    def luminance(color):
        values = [n / 255 for n in rgb(color)]
        linear = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in values]
        return sum(x * y for x, y in zip(linear, (.2126, .7152, .0722)))
    x, y = sorted((luminance(a), luminance(b)))
    return (y + .05) / (x + .05)


def apply(root):
    c = COLORS
    root.configure(bg=c["Background"])
    options = {
        "*background": c["Background"], "*foreground": c["Text"],
        "*font": (FONT, 12), "*selectBackground": c["Selection"],
        "*selectForeground": c["Text"], "*insertBackground": c["Accent"],
        "*highlightBackground": c["Outline"], "*highlightColor": c["Outline"],
        "*activeBackground": c["Hover"], "*activeForeground": c["Text"],
        "*disabledForeground": c["Muted"], "*Entry.background": c["Panel"],
        "*Entry.readonlyBackground": c["Panel"], "*Text.background": c["Panel"],
        "*Listbox.background": c["Panel"], "*Checkbutton.selectColor": c["Panel"],
        "*Button.background": c["Panel"], "*Button.relief": "flat",
        "*Button.borderWidth": 0, "*Button.highlightThickness": 1,
        "*Entry.relief": "flat", "*Entry.highlightThickness": 1,
        "*Text.relief": "flat", "*Text.highlightThickness": 1,
        "*Listbox.relief": "flat", "*Listbox.highlightThickness": 1,
    }
    for key, value in options.items():
        root.option_add(key, value, 80)
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure("Vertical.TScrollbar", background=c["Panel"],
                    troughcolor=c["Background"], arrowcolor=c["Accent"],
                    bordercolor=c["Outline"], lightcolor=c["Panel"], darkcolor=c["Panel"])
    style.map("Vertical.TScrollbar", background=[("pressed", c["Pressed"]), ("active", c["Hover"])])
    return style


def button(parent, text, command, primary=False, compact=False):
    c = COLORS
    return tk.Button(parent, text=text, command=command,
                     bg=c["Selection"] if primary else c["Panel"], fg=c["Text"],
                     activebackground=c["Hover"], activeforeground=c["Text"],
                     highlightbackground=c["Outline"], highlightcolor=c["Outline"],
                     highlightthickness=1, relief="flat", bd=0,
                     padx=8 if compact else 14, pady=4 if compact else 8,
                     font=(FONT, 11, "bold"), takefocus=True)


def dialog(parent, title):
    window = tk.Toplevel(parent)
    window.withdraw()
    window.title(title + " | Purge City Projects")
    window.configure(bg=COLORS["Background"])
    if parent.winfo_viewable():
        window.transient(parent)
    window.resizable(False, False)
    return window


def center(window):
    window.update_idletasks()
    w = window.winfo_reqwidth()
    h = window.winfo_reqheight()
    # Use the Tk-scaled requested dimensions; never start at a screen corner.
    x = max(0, (window.winfo_screenwidth() - w) // 2)
    y = max(0, (window.winfo_screenheight() - h) // 2)
    window.geometry(f"+{x}+{y}")


def show(window):
    center(window)
    window.deiconify()
    window.lift()
    window.grab_set()


def heading(parent, title):
    tk.Label(parent, text=PUBLISHER, fg=COLORS["Outline"],
             font=(FONT, 10, "bold")).pack(anchor="w")
    tk.Label(parent, text=title, fg=COLORS["Accent"],
             font=(FONT, 18, "bold")).pack(anchor="w", pady=(2, 8))


def notice(parent, title, text):
    previous = parent.grab_current()
    window = dialog(parent, title)
    body = tk.Frame(window)
    body.pack(padx=18, pady=14, fill="both")
    heading(body, title)
    tk.Label(body, text=str(text), justify="left", wraplength=480).pack(anchor="w", pady=(0, 12))
    ok = button(body, "OK", window.destroy, primary=True)
    ok.pack(anchor="e")
    window.bind("<Escape>", lambda event: window.destroy())
    window.bind("<Return>", lambda event: window.destroy())
    show(window)
    ok.focus_set()
    parent.wait_window(window)
    if previous is not None and previous.winfo_exists():
        previous.grab_set()


def csharp():
    lines = ["// Generated from git_monitor.theme; do not edit.",
             "using System.Drawing;", "namespace PurgeCity.GitMonitor", "{",
             "    internal static class Brand", "    {"]
    for name, value in COLORS.items():
        r, g, b = rgb(value)
        lines.append(f"        public static readonly Color {name} = Color.FromArgb({r}, {g}, {b});")
    lines.extend(["    }", "}", ""])
    return "\n".join(lines)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--csharp":
        raise SystemExit("Usage: python -m git_monitor.theme --csharp OUTPUT.cs")
    Path(sys.argv[2]).write_text(csharp(), encoding="utf-8")
