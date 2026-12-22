"""Compact Tk UI. All Tk operations remain on the main thread."""
from pathlib import Path
import queue
import time
import tkinter as tk
from tkinter import ttk, filedialog, font as tkfont
from dataclasses import replace
import webbrowser

from .config import Settings, save, valid_repo, MAX_REPOSITORIES
from .github import find_gh, portable_cli_path
from .worker import Worker, Request
from .monitor import relabel_snapshot
from .windows import chime, native_topmost, store_limited_token, forget_limited_token

from . import theme

BG = theme.COLORS["Background"]
PANEL = theme.COLORS["Panel"]
TEXT = theme.COLORS["Text"]
PINK = theme.COLORS["Accent"]
LIME = theme.COLORS["Outline"]
MUTED = theme.COLORS["Muted"]
COLORS = theme.STATUS
# The original compact runner monitor uses a bright dot and softer halo.
LAMP_COLORS = {"IDLE": ("#39ff14", "#276323"), "BUSY": ("#ff303e", "#742531"),
               "OFFLINE": ("#85808e", "#4a4056"), "UNKNOWN": ("#85808e", "#4a4056")}


# Match the original monitor's fixed twelve-character text column. Measure
# the same font at the current DPI so long names wrap vertically, never widen
# the whole monitor as jobs or runner labels change.
COMPACT_LABEL_CHARS = 12

# The context menu is transient, so prioritize readable type over the tiny
# runner layout. Explicit colors/font prevent inheritance of miniature text.
MENU_STYLE = dict(background="#DACAF0", foreground="#000000",
                  activebackground="#C4AFE5", activeforeground="#000000",
                  disabledforeground="#51445E", selectcolor="#352340",
                  font=(theme.FONT, 13), borderwidth=1, relief="solid")
MENU_HEADING_FONT = (theme.FONT, 14, "bold")


def compact_runner_label(parent):
    font = (theme.FONT, 10, "bold")
    line_width = tkfont.Font(root=parent, font=font).measure("0" * COMPACT_LABEL_CHARS)
    return tk.Label(parent, bg=BG, fg="#85808e", font=font,
                    anchor="w", justify="left", cursor="hand2",
                    width=COMPACT_LABEL_CHARS, wraplength=max(1, line_width))


class MonitorWindow:
    def __init__(self, root, directory, settings):
        self.root, self.directory, self.settings = root, directory, settings
        self.generation = 0
        self.pending = False
        self.closed = False
        self.snapshot = None
        self.next_poll = 0.0
        self.next_topmost = 0.0
        self.next_update = time.monotonic() + 30
        self.available_update = None
        self.timer = None
        self.pointer = None
        self.dragged = False
        self.rendered = None
        self.layout = None
        self.cells = {}
        self.current_lights = {}
        self.menu_open = False
        self.nickname_window = None
        self.mobile = None
        self.dialog = None
        self.worker = None
        self.error = ""
        root.title("Git Monitor | Purge City Projects")
        theme.apply(root)
        root.configure(highlightthickness=0, bd=0)
        root.resizable(False, False)
        root.overrideredirect(True)
        icon = Path(__file__).resolve().parents[1] / "git-monitor.ico"
        if not icon.is_file():
            icon = directory / "git-monitor.ico"
        if icon.is_file():
            root.iconbitmap(default=str(icon))
            root.iconbitmap(str(icon))
        root.attributes("-topmost", settings.always_on_top)
        # Match the original floating monitor: no title strip, cards or
        # persistent toolbar. All secondary actions are in the context menu.
        self.on_top = tk.BooleanVar(root, value=settings.always_on_top)
        self.menu = tk.Menu(root, tearoff=False, **MENU_STYLE)
        self.menu.add_command(label="Purge City Projects", state="disabled",
                              font=MENU_HEADING_FONT, foreground="#000000")
        self.menu.add_separator()
        self.menu.add_command(label="Refresh", command=self.refresh_now)
        self.menu.add_command(label="Setup / display options", command=self.open_settings)
        self.menu.add_command(label="Runner nicknames…", command=self.open_nicknames)
        self.menu.add_checkbutton(label="Always on top", variable=self.on_top, command=self.toggle_topmost)
        self.menu.add_command(label="Phone access…", command=self.phone_access)
        self.menu.add_command(label="Disable phone access", command=self.disable_phone,
                              state="normal" if settings.mobile_enabled else "disabled")
        self.phone_disable_index = self.menu.index("end")
        self.menu.add_command(label="No update available", command=self.open_update, state="disabled")
        self.update_menu_index = self.menu.index("end")
        self.menu.add_separator()
        self.menu.add_command(label="Close", command=self.close)
        self.footer = tk.Label(root, bg=BG, fg=MUTED, font=(theme.FONT, 10), anchor="w",
                               justify="left", wraplength=320)
        body = tk.Frame(root, bg=BG)
        body.pack(fill="both", expand=True, padx=10, pady=8)
        self.canvas = tk.Canvas(body, bg=BG, highlightthickness=0, bd=0)
        self.scroll = ttk.Scrollbar(body, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.panel = tk.Frame(self.canvas, bg=BG)
        self.canvas.create_window((0, 0), window=self.panel, anchor="nw")
        for widget in (root, body, self.canvas, self.panel, self.footer):
            self.bind_pointer(widget)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.render()
        self.worker = Worker()
        try:
            self.tick()
            if settings.repositories and settings.mobile_enabled:
                self.start_phone()
            if not settings.repositories:
                theme.center(root)
                root.after(150, self.open_settings)
        except BaseException:
            self.worker.close()
            raise

    def bind_pointer(self, widget, light=None):
        widget.bind("<ButtonPress-1>", lambda event: self.down(event, light))
        widget.bind("<B1-Motion>", self.move)
        widget.bind("<ButtonRelease-1>", self.up)
        widget.bind("<Button-3>", self.show_menu)

    def start_phone(self):
        if self.mobile is not None and self.mobile.stop.is_set():
            if self.mobile.thread and self.mobile.thread.is_alive():
                return False
            self.mobile = None
        if self.mobile is None:
            from .mobile_monitor import Companion
            self.mobile = Companion(self.directory / "mobile")
            self.mobile.publish(self.snapshot if self.fresh() else None)
        self.mobile.start()
        return True

    def phone_access(self):
        from tkinter import messagebox
        if not self.settings.mobile_enabled:
            if not messagebox.askyesno("Enable phone access?",
                    "Allow a paired phone on your private Wi-Fi to read runner status over HTTPS? "
                    "GitHub credentials are never sent to the phone. You can disable this anytime.", parent=self.root):
                return
            settings = replace(self.settings, mobile_enabled=True)
            try:
                save(self.directory, settings)
            except (OSError, ValueError) as exc:
                theme.notice(self.root, "Settings not saved", str(exc))
                return
            self.settings = settings
            self.menu.entryconfigure(self.phone_disable_index, state="normal")
        if self.start_phone():
            self.mobile.show(self.root)
        else:
            theme.notice(self.root, "Phone access", "The previous local listener is stopping. Reopen Phone access.")

    def disable_phone(self):
        settings = replace(self.settings, mobile_enabled=False)
        try:
            save(self.directory, settings)
        except (OSError, ValueError) as exc:
            theme.notice(self.root, "Settings not saved", str(exc))
            return
        self.settings = settings
        if self.mobile is not None:
            self.mobile.close()
        self.menu.entryconfigure(self.phone_disable_index, state="disabled")

    def open_nicknames(self):
        if self.nickname_window is not None:
            self.nickname_window.lift()
            return
        if self.dialog is not None:
            self.dialog.window.lift()
            return
        names = {light.runner.name.casefold(): light.runner.name
                 for light in self.snapshot.lights} if self.snapshot else {}
        if not names:
            theme.notice(self.root, "Runner nicknames", "Wait for the first runner list, then reopen this menu.")
            return
        window = self.nickname_window = theme.dialog(self.root, "Runner nicknames")
        body = tk.Frame(window)
        body.pack(fill="both", expand=True, padx=18, pady=14)
        theme.heading(body, "Runner nicknames")
        tk.Label(body, text="Choose friendly display names. Leave a nickname blank to use the registered name.",
                 fg=MUTED, wraplength=500, justify="left").pack(anchor="w")
        header = tk.Frame(body)
        header.pack(fill="x", pady=(10, 4))
        tk.Label(header, text="Registered runner", fg=PINK, width=24, anchor="w").pack(side="left")
        tk.Label(header, text="Nickname", fg=PINK, anchor="w").pack(side="left")
        container = tk.Frame(body)
        container.pack(fill="both", expand=True)
        canvas = tk.Canvas(container, bg=BG, highlightthickness=0, width=500, height=min(350, max(90, 38 * len(names))))
        canvas.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
        scroll.pack(side="right", fill="y")
        canvas.configure(yscrollcommand=scroll.set)
        rows = tk.Frame(canvas)
        item = canvas.create_window((0, 0), window=rows, anchor="nw")
        rows.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(item, width=event.width))
        values = {}
        for key, name in sorted(names.items()):
            row = tk.Frame(rows)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=name, width=24, anchor="w", wraplength=190, justify="left").pack(side="left")
            var = values[key] = tk.StringVar(window, value=self.settings.aliases.get(key, ""))
            tk.Entry(row, textvariable=var).pack(side="left", fill="x", expand=True, ipady=3)
        def close():
            self.nickname_window = None
            window.destroy()
            self.next_topmost = 0
            self.schedule_tick(0)
        def apply():
            aliases = dict(self.settings.aliases)
            for key, value in values.items():
                if value.get().strip():
                    aliases[key] = value.get().strip()
                else:
                    aliases.pop(key, None)
            try:
                settings = Settings.parse(replace(self.settings, aliases=aliases).mapping())
                save(self.directory, settings)
            except (ValueError, OSError) as exc:
                theme.notice(window, "Nicknames not saved", str(exc))
                return
            self.settings = settings
            if self.snapshot is not None:
                self.snapshot = relabel_snapshot(self.snapshot, settings)
                if self.mobile is not None and self.settings.mobile_enabled:
                    self.mobile.publish(replace(self.snapshot, alerts=()) if self.fresh() else None)
            self.render()
            close()
        actions = tk.Frame(body)
        actions.pack(fill="x", pady=(10, 0))
        theme.button(actions, "Cancel", close).pack(side="right", padx=(8, 0))
        theme.button(actions, "Save nicknames", apply, primary=True).pack(side="right")
        window.protocol("WM_DELETE_WINDOW", close)
        window.bind("<Escape>", lambda event: close())
        theme.show(window)

    def refresh_now(self):
        self.next_poll = 0
        self.schedule_tick(0)

    def toggle_topmost(self):
        settings = replace(self.settings, always_on_top=self.on_top.get())
        try:
            save(self.directory, settings)
        except (OSError, ValueError) as exc:
            self.on_top.set(self.settings.always_on_top)
            theme.notice(self.root, "Settings not saved", str(exc))
            return
        self.settings = settings
        self.root.attributes("-topmost", settings.always_on_top)
        native_topmost(self.root, settings.always_on_top)
        self.next_topmost = 0
        self.schedule_tick(0)

    def show_menu(self, event):
        self.pointer = None
        self.dragged = False
        self.menu_open = True
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()
            self.menu_open = False
            self.next_topmost = 0
        return "break"

    def down(self, event, light):
        self.pointer = (event.x_root, event.y_root, self.root.winfo_x(), self.root.winfo_y(), light)
        self.dragged = False
        return "break"

    def move(self, event):
        if self.pointer is not None:
            x, y, left, top, _ = self.pointer
            dx, dy = event.x_root - x, event.y_root - y
            if self.dragged or max(abs(dx), abs(dy)) >= 4:
                self.dragged = True
                self.root.geometry(f"{left + dx:+d}{top + dy:+d}")
        return "break"

    def up(self, event):
        if self.pointer is not None:
            self.move(event)
            light = self.current_lights.get(self.pointer[-1])
            dragged = self.dragged
            self.pointer = None
            if not dragged and light and light.assignment and self.fresh():
                if self.snapshot and light in self.snapshot.lights:
                    try:
                        webbrowser.open_new_tab(light.assignment.url)
                    except (OSError, webbrowser.Error):
                        theme.notice(self.root, "Browser unavailable", "Could not open the job in your browser.")
            elif not dragged:
                self.next_poll = 0
                self.schedule_tick(0)
        return "break"

    def fresh(self):
        return (not self.error and self.snapshot is not None and
                time.monotonic() - self.snapshot.captured_at <= max(60, 2 * self.settings.refresh + 10))

    @staticmethod
    def runner_key(light):
        return (light.runner.id, light.runner.name.casefold())

    def render(self):
        fresh = self.fresh()
        lights = self.snapshot.lights if self.snapshot else ()
        signature = (lights, fresh, self.settings.columns, self.error,
                     self.snapshot.unavailable_repositories if self.snapshot else 0,
                     bool(self.settings.repositories), self.available_update)
        if signature == self.rendered:
            return
        self.rendered = signature
        self.current_lights = {self.runner_key(light): light for light in lights}
        layout = (tuple(self.current_lights), self.settings.columns, bool(self.settings.repositories))
        if layout != self.layout:
            self.layout = layout
            for child in self.panel.winfo_children():
                child.destroy()
            self.cells.clear()
            if not lights:
                if not self.settings.repositories:
                    theme.button(self.panel, "Get started", self.open_settings, primary=True).grid(
                        row=0, column=0, padx=8, pady=8, sticky="w")
                else:
                    tk.Label(self.panel, text="No confirmed runners. Right-click for setup.",
                             bg=BG, fg=MUTED, wraplength=280, justify="left").grid(row=0, column=0)
            for i, key in enumerate(self.current_lights):
                cell = tk.Frame(self.panel, bg=BG, cursor="hand2")
                cell.grid(row=i // self.settings.columns, column=i % self.settings.columns,
                          sticky="w", padx=(3, 11), pady=3)
                lamp = tk.Canvas(cell, width=30, height=30, bg=BG, highlightthickness=0,
                                 bd=0, cursor="hand2")
                lamp.pack(side="left")
                halo = lamp.create_oval(1, 1, 29, 29, fill="#4a4056", outline="")
                dot = lamp.create_oval(5, 5, 25, 25, fill="#85808e", outline="")
                label = compact_runner_label(cell)
                label.pack(side="left", padx=(3, 0))
                for widget in (cell, lamp, label):
                    self.bind_pointer(widget, key)
                self.cells[key] = (lamp, halo, dot, label)
        for key, light in self.current_lights.items():
            state = light.state if fresh else "UNKNOWN"
            color, glow = LAMP_COLORS[state]
            lamp, halo, dot, label = self.cells[key]
            status = light.assignment.tag if state == "BUSY" and light.assignment else state
            lamp.itemconfigure(halo, fill=glow)
            lamp.itemconfigure(dot, fill=color)
            label.configure(text=light.label + "\n" + status, fg=color)
        self.panel.update_idletasks()
        width = max(100, self.panel.winfo_reqwidth())
        requested_height = self.panel.winfo_reqheight()
        height = min(400, max(30, requested_height))
        self.canvas.configure(width=width, height=height, scrollregion=self.canvas.bbox("all"))
        if requested_height > height:
            self.scroll.pack(side="right", fill="y")
        else:
            self.scroll.pack_forget()
            self.canvas.yview_moveto(0)
        message = self.error[:85] if self.error else (
            "Runner status stale" if self.snapshot and not fresh else
            f"{self.snapshot.unavailable_repositories} unavailable" if self.snapshot and self.snapshot.unavailable_repositories else
            "Update available — right-click" if self.available_update else "")
        if message:
            # An error or update message must not widen a compact runner grid.
            self.footer.configure(text=message, fg=COLORS["BUSY"] if self.error else MUTED,
                                  wraplength=max(80, width - 16))
            self.footer.pack(side="bottom", fill="x", padx=8, pady=(0, 4))
        else:
            self.footer.pack_forget()

    def schedule_tick(self, delay):
        if self.closed:
            return
        if self.timer is not None:
            self.root.after_cancel(self.timer)
        self.timer = self.root.after(max(0, int(delay)), self.tick)

    def open_update(self):
        if self.available_update:
            _, url = self.available_update
            try:
                webbrowser.open_new_tab(url)
            except (OSError, webbrowser.Error):
                theme.notice(self.root, "Update available", url)

    def tick(self):
        self.timer = None
        if self.closed:
            return
        while True:
            try:
                result = self.worker.results.get_nowait()
            except queue.Empty:
                break
            self.pending = False
            if result.generation != self.generation:
                self.next_poll = 0
                continue
            if result.kind == "update":
                self.next_update = time.monotonic() + 6 * 3600
                if not result.error:
                    self.available_update = result.value
                    if result.value:
                        self.menu.entryconfigure(self.update_menu_index, label="Update " + result.value[0], state="normal")
                    else:
                        self.menu.entryconfigure(self.update_menu_index, label="No update available", state="disabled")
                continue
            if result.kind in ("discover", "auth", "install"):
                if self.dialog is not None:
                    self.dialog.discovery_result(result)
                continue
            self.next_poll = time.monotonic() + self.settings.refresh
            if result.error:
                self.error = result.error
                if self.mobile is not None and self.settings.mobile_enabled:
                    self.mobile.publish(None)
            else:
                self.error = ""
                self.snapshot = relabel_snapshot(result.value, self.settings)
                if self.mobile is not None and self.settings.mobile_enabled:
                    self.mobile.publish(self.snapshot)
                if self.settings.sounds and result.value.alerts:
                    chime(all(result.value.alerts), self.settings.sound_mode)
        self.render()
        now = time.monotonic()
        if (self.settings.always_on_top and now >= self.next_topmost and not self.pointer
                and self.dialog is None and self.nickname_window is None and not self.menu_open):
            self.next_topmost = now + 2
            try:
                native_topmost(self.root, True)
            except (OSError, tk.TclError):
                pass
        if self.dialog is None and self.settings.repositories and not self.pending and now >= self.next_poll:
            self.pending = self.worker.submit(Request("poll", self.generation, self.settings, self.directory))
        if (self.dialog is None and self.settings.repositories and not self.pending
                and now >= self.next_update):
            self.pending = self.worker.submit(Request("update", self.generation, self.settings))
        # Fast response only while an operation is running. Otherwise sleep until
        # the next refresh, update check, or topmost reaffirmation.
        if self.pending:
            delay = 250
        elif self.dialog is not None:
            delay = 1000
        else:
            deadlines = [self.next_poll, self.next_update] if self.settings.repositories else []
            if self.settings.always_on_top and not self.pointer and not self.menu_open and self.nickname_window is None:
                deadlines.append(self.next_topmost)
            if self.snapshot is not None and self.fresh():
                deadlines.append(self.snapshot.captured_at + max(60, 2 * self.settings.refresh + 10))
            delay = min(30000, max(100, int((min(deadlines, default=now + 30) - now) * 1000)))
        self.schedule_tick(delay)

    def open_settings(self):
        if self.nickname_window is not None:
            self.nickname_window.lift()
            return
        if self.dialog is None:
            self.dialog = SettingsDialog(self)
            self.dialog.window.after_idle(self.dialog.check_connection)
        else:
            self.dialog.window.lift()

    def invalidate_access_snapshot(self, message=""):
        """Discard data obtained under a previous credential or repository selection."""
        self.generation += 1
        self.snapshot = None
        self.error = message
        self.next_poll = 0
        if self.mobile is not None:
            self.mobile.clear()
        self.render()
        self.schedule_tick(0)

    def apply_settings(self, settings):
        save(self.directory, settings)
        previous = self.settings
        self.settings = settings
        self.on_top.set(settings.always_on_top)
        if (previous.auth_mode, previous.cli_path, previous.repositories) != (
                settings.auth_mode, settings.cli_path, settings.repositories):
            self.invalidate_access_snapshot()
        else:
            self.generation += 1
            self.snapshot = None
            if self.mobile is not None:
                self.mobile.publish(None)
            self.error = ""
            self.next_poll = 0
        self.root.attributes("-topmost", settings.always_on_top)
        native_topmost(self.root, settings.always_on_top)
        self.render()
        self.schedule_tick(0)

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            if self.timer is not None:
                self.root.after_cancel(self.timer)
        except tk.TclError:
            # Windows or Tk may already have destroyed the window.
            pass
        finally:
            try:
                if getattr(self, "mobile", None) is not None:
                    self.mobile.close()
                if self.worker is not None:
                    self.worker.close()
            finally:
                try:
                    self.root.destroy()
                except tk.TclError:
                    pass


class SettingsDialog:
    """Readable first-run connection and repository selection; advanced controls optional."""
    def __init__(self, app):
        self.app = app
        window = self.window = theme.dialog(app.root, "Git Monitor setup")
        window.resizable(True, True)
        window.protocol("WM_DELETE_WINDOW", self.close)
        settings = app.settings
        self.cli = settings.cli_path
        self.auth_mode = settings.auth_mode
        self.portable = portable_cli_path(app.directory)
        self.names = {name.casefold(): name for name in settings.repositories}
        self.selected = {name.casefold(): tk.BooleanVar(window, value=True) for name in settings.repositories}
        self.status = tk.StringVar(window, value="Checking GitHub access…")
        self.search = tk.StringVar(window)
        self.manual = tk.StringVar(window)
        header = tk.Frame(window)
        header.pack(fill="x", padx=20, pady=(14, 0))
        theme.heading(header, "Set up Git Monitor")
        tk.Label(header, text="See which GitHub Actions runners are idle, busy or offline. Right-click the compact monitor for setup and controls.",
                 fg=MUTED, wraplength=560, justify="left").pack(anchor="w")
        connection = tk.Frame(window)
        connection.pack(fill="x", padx=20, pady=(12, 0))
        tk.Label(connection, text="1. Connect to GitHub", fg=PINK, font=(theme.FONT, 14, "bold")).pack(anchor="w")
        tk.Label(connection, textvariable=self.status, wraplength=560, justify="left").pack(anchor="w", pady=5)
        buttons = tk.Frame(connection)
        buttons.pack(fill="x")
        self.connect = theme.button(buttons, "GitHub CLI sign-in", self.sign_in)
        self.connect.pack(side="left", padx=(0, 6))
        self.retry = theme.button(buttons, "Refresh connection", self.check_connection)
        self.retry.pack(side="left")
        helpers = tk.Frame(connection)
        helpers.pack(fill="x", pady=(5, 0))
        theme.button(helpers, "GitHub CLI website", self.get_cli).pack(side="left", padx=(0, 6))
        self.locate = theme.button(helpers, "Locate existing CLI…", self.locate_cli)
        self.locate.pack(side="left")
        restricted = tk.Frame(connection)
        restricted.pack(fill="x", pady=(6, 0))
        self.restricted = theme.button(restricted, "Restricted token (recommended)", self.limited_sign_in, primary=True)
        self.restricted.pack(side="left", padx=(0, 6))
        self.forget_token = theme.button(restricted, "Forget token", self.remove_limited_token)
        self.forget_token.pack(side="left")
        self.auth_label = tk.Label(connection, text=self.auth_description(), fg=MUTED, wraplength=560, justify="left")
        self.auth_label.pack(anchor="w", pady=(3, 0))
        tk.Label(window, text="2. Select repositories to monitor", fg=PINK,
                 font=(theme.FONT, 14, "bold")).pack(anchor="w", padx=20, pady=(12, 2))
        tk.Label(window, text="Choose repositories where you have permission to view self-hosted runners.",
                 fg=MUTED, wraplength=560, justify="left").pack(anchor="w", padx=20)
        filters = tk.Frame(window)
        filters.pack(fill="x", padx=20, pady=(6, 3))
        tk.Label(filters, text="Search").pack(side="left", padx=(0, 8))
        tk.Entry(filters, textvariable=self.search).pack(side="left", fill="x", expand=True, ipady=3)
        self.count = tk.Label(filters, fg=LIME)
        self.count.pack(side="right", padx=(8, 0))
        holder = tk.Frame(window, bg=PANEL)
        holder.pack(fill="both", expand=True, padx=20, pady=4)
        self.canvas = tk.Canvas(holder, bg=PANEL, highlightthickness=0, height=180, width=540)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        bar.pack(side="right", fill="y")
        self.canvas.configure(yscrollcommand=bar.set)
        self.rows = tk.Frame(self.canvas, bg=PANEL)
        item = self.canvas.create_window((0, 0), window=self.rows, anchor="nw")
        self.rows.bind("<Configure>", lambda event: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda event: self.canvas.itemconfigure(item, width=event.width))
        self.search.trace_add("write", lambda *args: self.draw_repositories())
        manual = tk.Frame(window)
        manual.pack(fill="x", padx=20, pady=4)
        tk.Label(manual, text="Or add by name:").pack(side="left", padx=(0, 6))
        entry = tk.Entry(manual, textvariable=self.manual)
        entry.pack(side="left", fill="x", expand=True, ipady=3)
        entry.bind("<Return>", lambda event: self.add_repository())
        theme.button(manual, "Add", self.add_repository).pack(side="left", padx=(6, 0))
        self.advanced = tk.Frame(window)
        self.columns = tk.StringVar(value=str(settings.columns))
        self.refresh = tk.StringVar(value=str(settings.refresh))
        self.top = tk.BooleanVar(value=settings.always_on_top)
        self.sounds = tk.BooleanVar(value=settings.sounds)
        self.sound_mode = tk.StringVar(value=settings.sound_mode)
        self.advanced_button = theme.button(window, "Display options & aliases…", self.open_advanced)
        self.advanced_button.pack(anchor="w", padx=20, pady=4)
        self.alias_text = "\n".join(f"{k}={v}" for k, v in settings.aliases.items())
        actions = tk.Frame(window)
        actions.pack(fill="x", padx=20, pady=(5, 14))
        theme.button(actions, "Cancel", self.close).pack(side="right", padx=(8, 0))
        self.save_button = theme.button(actions, "Start monitoring" if not settings.repositories else "Save settings",
                                        self.save, primary=True)
        self.save_button.pack(side="right")
        self.draw_repositories()
        window.bind("<Escape>", lambda event: self.close())
        theme.show(window)

    def auth_description(self):
        if self.auth_mode == "limited":
            return "Restricted token mode: only permitted repositories; no GitHub CLI account fallback."
        return "GitHub CLI account mode: convenient, but the account may have broader permissions than monitoring needs."

    def limited_sign_in(self):
        from tkinter import simpledialog, messagebox
        if self.app.pending:
            return
        if not messagebox.askyesno("Restricted GitHub access",
                "Create a fine-grained personal access token on GitHub, with an expiration, only selected repositories, "
                "Administration: read-only and Actions: read-only. Leave other permissions unset except required Metadata. "
                "The token belongs to one resource owner. Git Monitor stores it in Windows Credential Manager, "
                "not settings or logs. Saving the token changes this local credential immediately; choose Save settings "
                "to activate restricted monitoring. Open GitHub to create the token?",
                parent=self.window):
            return
        try:
            webbrowser.open_new_tab("https://github.com/settings/personal-access-tokens/new")
        except (OSError, webbrowser.Error):
            self.status.set("Open GitHub Settings > Developer settings > Fine-grained tokens.")
        token = simpledialog.askstring("Restricted token", "Paste only your fine-grained token here (local to this PC):",
                                       show="*", parent=self.window)
        if not token:
            return
        try:
            store_limited_token(self.app.directory, token.strip())
        except (RuntimeError, ValueError, OSError) as exc:
            theme.notice(self.window, "Credential not saved", str(exc))
            return
        finally:
            token = None
        if self.app.settings.auth_mode == "limited":
            self.app.invalidate_access_snapshot("Restricted credential changed; refreshing access.")
        self.auth_mode = "limited"
        self.auth_label.configure(text=self.auth_description())
        self.request("discover")

    def remove_limited_token(self):
        from tkinter import messagebox
        if self.app.pending or not messagebox.askyesno("Forget restricted token?",
                "Remove the saved restricted credential from Windows? This does not revoke it on GitHub. "
                "Restricted mode stops working until you supply a new token; it never falls back to CLI.",
                parent=self.window):
            return
        try:
            forget_limited_token(self.app.directory)
        except (RuntimeError, OSError) as exc:
            theme.notice(self.window, "Credential not removed", str(exc))
            return
        if self.app.settings.auth_mode == "limited":
            self.app.invalidate_access_snapshot("Restricted credential removed. Open Setup to reconnect.")
        self.status.set("Restricted credential removed. Revoke the token in GitHub settings if you no longer need it.")

    def get_cli(self):
        try:
            webbrowser.open_new_tab("https://cli.github.com/")
        except (OSError, webbrowser.Error):
            self.status.set("Open https://cli.github.com/ in your browser.")

    def locate_cli(self):
        chosen = filedialog.askopenfilename(parent=self.window, title="Locate the official GitHub CLI (gh.exe)",
                                            filetypes=[("GitHub CLI", "gh.exe"), ("Executables", "*.exe")])
        if not chosen:
            return
        path = Path(chosen)
        if path.name.casefold() != "gh.exe" or not path.is_absolute() or not path.is_file():
            self.status.set("Select gh.exe from your trusted GitHub CLI installation.")
            return
        self.cli = str(path)
        self.check_connection()

    def executable(self):
        if self.cli and Path(self.cli).is_file():
            return self.cli
        if self.portable.is_file():
            return str(self.portable)
        return find_gh()

    def busy(self, value):
        state = "disabled" if value else "normal"
        for control in (self.connect, self.retry, self.locate, self.save_button, self.restricted, self.forget_token):
            control.configure(state=state)

    def request(self, kind):
        if self.app.pending:
            self.status.set("A refresh is running. Select Refresh connection in a moment.")
            return
        executable = self.executable()
        settings = replace(self.app.settings, cli_path=executable or "", auth_mode=self.auth_mode)
        if self.app.worker.submit(Request(kind, self.app.generation, settings, self.app.directory)):
            self.app.pending = True
            self.app.schedule_tick(0)
            self.busy(True)
            self.status.set("Complete the one-time code and browser authorization in GitHub's sign-in window."
                            if kind == "auth" else "Downloading and verifying the official GitHub CLI…"
                            if kind == "install" else "Checking GitHub access and loading repositories…")

    def check_connection(self):
        if not self.window.winfo_exists():
            return
        if self.auth_mode == "limited":
            self.request("discover")
            return
        if not self.executable():
            self.status.set("GitHub CLI is needed to connect. Choose Sign in with GitHub to install it locally or locate an existing copy.")
            self.connect.configure(state="normal")
            return
        self.connect.configure(state="normal")
        self.request("discover")

    def sign_in(self):
        from tkinter import messagebox
        if self.app.pending:
            return
        if not messagebox.askyesno("GitHub CLI account", "GitHub CLI browser sign-in may grant broader account access. "
                "Git Monitor uses read-only requests. A restricted token is recommended for least privilege. Continue with CLI?",
                parent=self.window):
            return
        self.auth_mode = "cli"
        self.auth_label.configure(text=self.auth_description())
        if self.executable():
            self.request("auth")
            return
        dialog = theme.dialog(self.window, "Connect to GitHub")
        body = tk.Frame(dialog)
        body.pack(fill="both", padx=20, pady=16)
        theme.heading(body, "GitHub CLI is required")
        tk.Label(body, text="Git Monitor uses GitHub's official free command-line tool for secure sign-in. Download a verified portable copy into your Git Monitor settings folder (no administrator access), or select an existing copy. Then sign in with your browser.", wraplength=520, justify="left").pack(anchor="w", pady=(0, 12))
        tk.Label(body, text=str(self.portable.parent), wraplength=520, fg=MUTED, justify="left").pack(anchor="w", pady=(0, 8))
        def close():
            dialog.destroy()
            self.window.grab_set()
        def install():
            close()
            self.request("install")
        def locate():
            close()
            self.locate_cli()
        theme.button(body, "Download official GitHub CLI", install, primary=True).pack(fill="x", pady=4)
        theme.button(body, "Locate existing CLI…", locate).pack(fill="x", pady=4)
        theme.button(body, "Cancel", close).pack(anchor="e", pady=4)
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda event: close())
        theme.show(dialog)

    def discovery_result(self, result):
        self.busy(False)
        if result.kind == "install":
            if result.error:
                self.status.set(result.error + " Try again or locate an existing CLI.")
                return
            self.cli = result.value
            self.status.set("GitHub CLI is ready. Opening GitHub sign-in…")
            self.request("auth")
            return
        if result.error:
            self.status.set(("Choose Restricted token to connect, or explicitly choose CLI sign-in. "
                             if self.auth_mode == "limited" else
                             "Could not load repositories. Check sign-in and access. ") + result.error)
            return
        self.status.set("Connected to GitHub. Select the repositories you want to monitor. "
                        "Restricted tokens require explicit access to each selected repository.")
        for name in result.value:
            key = name.casefold()
            self.names.setdefault(key, name)
            if key not in self.selected:
                self.selected[key] = tk.BooleanVar(self.window, value=False)
        self.draw_repositories()

    def draw_repositories(self):
        for widget in self.rows.winfo_children():
            widget.destroy()
        needle = self.search.get().strip().casefold()
        visible = [key for key in sorted(self.names) if needle in key]
        if not visible:
            tk.Label(self.rows, text="No matching repositories." if needle else "Connect to GitHub to discover repositories.",
                     bg=PANEL, fg=MUTED, padx=10, pady=12).pack(anchor="w")
        for key in visible:
            tk.Checkbutton(self.rows, text=self.names[key], variable=self.selected[key],
                           bg=PANEL, anchor="w", padx=10, pady=3, command=self.selection_changed).pack(fill="x", anchor="w")
        self.selection_changed()

    def selection_changed(self):
        count = sum(var.get() for var in self.selected.values())
        self.count.configure(text=f"{count} / {MAX_REPOSITORIES} selected",
                             fg=LIME if count <= MAX_REPOSITORIES else COLORS["BUSY"])

    def add_repository(self):
        name = self.manual.get().strip()
        if not valid_repo(name):
            self.status.set("Enter a repository as owner/repository, for example octocat/Hello-World.")
            return
        key = name.casefold()
        self.names.setdefault(key, name)
        if key not in self.selected:
            self.selected[key] = tk.BooleanVar(self.window, value=True)
        else:
            self.selected[key].set(True)
        self.manual.set("")
        self.search.set("")
        self.draw_repositories()

    def open_advanced(self):
        dialog = theme.dialog(self.window, "Display options")
        body = tk.Frame(dialog)
        body.pack(fill="both", padx=20, pady=14)
        theme.heading(body, "Display options")
        columns = tk.StringVar(dialog, value=self.columns.get())
        refresh = tk.StringVar(dialog, value=self.refresh.get())
        top = tk.BooleanVar(dialog, value=self.top.get())
        sounds = tk.BooleanVar(dialog, value=self.sounds.get())
        sound_mode = tk.StringVar(dialog, value=self.sound_mode.get())
        for label, variable in (("Monitor columns (1–6)", columns), ("Refresh seconds (15–300)", refresh)):
            row = tk.Frame(body)
            row.pack(fill="x", pady=4)
            tk.Label(row, text=label).pack(side="left")
            tk.Entry(row, textvariable=variable, width=8).pack(side="right")
        tk.Checkbutton(body, text="Always on top", variable=top).pack(anchor="w")
        tk.Checkbutton(body, text="Play sounds when a job finishes", variable=sounds).pack(anchor="w")
        tk.Label(body, text="Completion sound", fg=PINK).pack(anchor="w", pady=(8, 2))
        for label, value in (("Ledger chirps", "ledger"), ("Retro pew", "pew"), ("Windows system sounds", "system")):
            tk.Radiobutton(body, text=label, variable=sound_mode, value=value).pack(anchor="w")
        preview = tk.Frame(body)
        preview.pack(anchor="w", pady=3)
        theme.button(preview, "Preview success", lambda: chime(True, sound_mode.get())).pack(side="left", padx=(0, 5))
        theme.button(preview, "Preview failure", lambda: chime(False, sound_mode.get())).pack(side="left")
        tk.Label(body, text="Optional runner aliases: runner name = display name", fg=PINK).pack(anchor="w", pady=(10, 3))
        aliases = tk.Text(body, width=44, height=5, padx=6, pady=6)
        aliases.pack(fill="both")
        aliases.insert("1.0", self.alias_text)
        def close():
            dialog.destroy()
            self.window.grab_set()
        def apply():
            self.columns.set(columns.get())
            self.refresh.set(refresh.get())
            self.top.set(top.get())
            self.sounds.set(sounds.get())
            self.sound_mode.set(sound_mode.get())
            self.alias_text = aliases.get("1.0", "end")
            close()
        theme.button(body, "Apply display options", apply, primary=True).pack(anchor="e", pady=(8, 0))
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda event: close())
        theme.show(dialog)

    def save(self):
        try:
            aliases = {}
            for line in self.alias_text.splitlines():
                if line.strip():
                    key, value = line.split("=", 1)
                    aliases[key.strip()] = value.strip()
            repositories = [self.names[k] for k in self.names if self.selected[k].get()]
            if not repositories:
                raise ValueError("Select at least one repository to start monitoring.")
            settings = Settings.parse(dict(repositories=repositories, aliases=aliases,
                columns=int(self.columns.get()), refresh=int(self.refresh.get()),
                always_on_top=self.top.get(), sounds=self.sounds.get(), cli_path=self.executable() or "",
                mobile_enabled=self.app.settings.mobile_enabled, sound_mode=self.sound_mode.get(), auth_mode=self.auth_mode))
            self.app.apply_settings(settings)
        except (ValueError, OSError, tk.TclError) as exc:
            theme.notice(self.window, "Settings not saved", str(exc))
            return
        self.close()

    def close(self):
        self.app.dialog = None
        self.window.destroy()
        if self.app.settings.repositories:
            if not self.app.root.winfo_viewable():
                theme.center(self.app.root)
                self.app.root.deiconify()
            self.app.schedule_tick(0)
        else:
            self.app.close()
