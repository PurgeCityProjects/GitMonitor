from pathlib import Path
import os
import hashlib
import io
import json
import zipfile
from types import SimpleNamespace
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock

from git_monitor.config import Settings, load, save
from git_monitor.github import GhClient, Budget, Unavailable, Cancelled, allowed_endpoint, discover_repositories, find_gh, MAX_RESPONSE_BYTES, install_portable_cli, portable_cli_path, select_public_update, version_key
from git_monitor.monitor import Collector
from git_monitor.worker import Worker, Request
from git_monitor.icon import icon_bytes, rgba
from git_monitor import theme
from git_monitor.ui import MonitorWindow, LAMP_COLORS, compact_runner_label, COMPACT_LABEL_CHARS, MENU_STYLE, MENU_HEADING_FONT
import tkinter as tk

A, B = "example/builds", "example/deploy"
def runner(id=1, name="Builder", busy=False, status="online"):
    return {"id": id, "name": name, "status": status, "busy": busy}

def job(status="in_progress", conclusion=None):
    return dict(id=17, run_id=9, runner_id=1, runner_name="Builder", status=status,
                conclusion=conclusion, name="[CI:BUILD] Compile")

class Provider:
    def __init__(self):
        self.rows = {A: [runner(busy=True)], B: [runner(2, "Deploy")]}
        self.current = job()
        self.calls = []
    def get(self, endpoint, deadline):
        self.calls.append(endpoint)
        if endpoint.startswith("user/repos?"):
            return [{"full_name": A}, {"full_name": B}, {"full_name": "invalid"}]
        if "/actions/runners?" in endpoint:
            repo = endpoint.split("/actions/")[0][6:]
            rows = self.rows.get(repo)
            if rows is None:
                raise Unavailable("Unavailable")
            return {"runners": rows, "total_count": len(rows)}
        if endpoint.startswith(f"repos/{A}/actions/runs?"):
            return {"workflow_runs": [{"id": 9, "name": "[CI:TEST] Pipeline"}], "total_count": 1}
        if endpoint.startswith(f"repos/{A}/actions/runs/9/jobs?"):
            return {"jobs": [self.current], "total_count": 1}
        if endpoint == f"repos/{A}/actions/jobs/17":
            if self.current is None:
                raise Unavailable("Unavailable")
            return self.current
        return {"workflow_runs": [], "total_count": 0}

class SettingsTests(unittest.TestCase):
    def test_sound_preference_default_mute_and_roundtrip(self):
        self.assertEqual(Settings.parse({}).sound_mode, "ledger")
        old = Settings.parse({"sounds": False})
        self.assertFalse(old.sounds)
        for mode in ("ledger", "pew", "system"):
            s = Settings.parse({"sound_mode": mode, "sounds": False})
            self.assertEqual(Settings.parse(s.mapping()), s)
        for bad in (None, 1, "file.wav", "custom"):
            with self.assertRaises(ValueError):
                Settings.parse({"sound_mode": bad})

    def test_procedural_chirps_short_bounded_and_distinct(self):
        import wave
        from array import array
        from git_monitor.windows import wave_bytes, _cached_cue
        seen = set()
        for mode, frames in (("ledger", 9120), ("pew", 10560)):
            for success in (True, False):
                data = wave_bytes(success, mode)
                self.assertEqual(data, wave_bytes(success, mode))
                self.assertIs(_cached_cue(success, mode), _cached_cue(success, mode))
                with wave.open(io.BytesIO(data), "rb") as wav:
                    self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()), (1, 2, 24000, frames))
                    samples = array("h")
                    samples.frombytes(wav.readframes(frames))
                self.assertGreater(max(map(abs, samples)), 1000)
                self.assertLess(max(map(abs, samples)), 9000)
                self.assertNotIn(data, seen)
                seen.add(data)
        with self.assertRaises(ValueError):
            wave_bytes(True, "custom")

    def test_nickname_relabels_without_changing_runner_job_or_alert(self):
        from git_monitor.monitor import Runner, Assignment, Light, Snapshot, relabel_snapshot
        runner = Runner(1, 'builder', 'BUSY', ('example/project',))
        job = Assignment('example/project', 2, 3, 1, 'builder', 'Build', 'Build')
        snap = Snapshot((Light(runner, 'builder', 'BUSY', job),), (True,), 0, 42)
        changed = relabel_snapshot(snap, Settings.parse({'aliases': {'builder': 'My builder'}}))
        self.assertEqual(changed.lights[0].label, 'My builder')
        self.assertIs(changed.lights[0].runner, runner)
        self.assertIs(changed.lights[0].assignment, job)
        self.assertEqual((changed.alerts, changed.captured_at), ((True,), 42))
        self.assertEqual(relabel_snapshot(changed, Settings()).lights[0].label, 'builder')
    def test_valid_and_roundtrip(self):
        s = Settings.parse(dict(repositories=[A, A.upper(), B], aliases={"Builder": "Build server"}, columns=3))
        self.assertEqual(s.repositories, (A, B))
        self.assertEqual(s.aliases, {"builder": "Build server"})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            save(path, s)
            self.assertEqual(load(path), s)
            self.assertEqual([p.name for p in path.iterdir()], ["settings.json"])
    def test_cli_path_roundtrip_and_old_settings(self):
        self.assertEqual(Settings.parse({}).cli_path, "")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            cli = str(path / ("gh.exe" if os.name == "nt" else "gh"))
            s = Settings.parse({"repositories": [A], "cli_path": cli})
            save(path, s)
            self.assertEqual(load(path).cli_path, cli)
        for bad in ("gh.exe", "../gh.exe", "bad.exe", 42):
            with self.assertRaises(ValueError):
                Settings.parse({"cli_path": bad})

    def test_reject_invalid_input(self):
        for invalid in ({"repositories": ["../secret"]}, {"columns": True}, {"refresh": 1},
                        {"aliases": {"a": "\n"}}, {"repositories": "x/y"}, {"token": "secret"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Settings.parse(invalid)

class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.api = Provider()
        self.collector = Collector(self.api, Settings.parse(dict(repositories=[A, B], aliases={"Builder":"Build"})))
    def test_actual_assignment_and_exact_url(self):
        snapshot = self.collector.collect()
        build, deploy = snapshot.lights
        self.assertEqual((build.label, build.state, deploy.state), ("Build", "BUSY", "IDLE"))
        self.assertEqual(build.assignment.url, f"https://github.com/{A}/actions/runs/9/job/17")
        self.assertEqual(build.assignment.tag, "CI:BUILD")
        self.assertIsNone(deploy.assignment)
    def test_success_once(self):
        self.collector.collect()
        self.api.current = job("completed", "success")
        self.api.rows[A] = [runner()]
        self.assertEqual(self.collector.collect().alerts, (True,))
        self.assertEqual(self.collector.collect().alerts, ())
    def test_failure_once(self):
        self.collector.collect()
        self.api.current = job("completed", "failure")
        self.api.rows[A] = [runner()]
        self.assertEqual(self.collector.collect().alerts, (False,))
        self.assertEqual(self.collector.collect().alerts, ())
    def test_queued_does_not_link(self):
        self.api.current = job("queued")
        self.assertIsNone(self.collector.collect().lights[0].assignment)
    def test_exact_runner_name_with_internal_spaces(self):
        self.api.rows[A] = [runner(name="Build  machine", busy=True)]
        self.api.current["runner_name"] = "Build  machine"
        self.assertIsNotNone(self.collector.collect().lights[0].assignment)

    def test_wrong_runner_identity_does_not_link(self):
        self.api.current["runner_id"] = 777
        self.assertIsNone(self.collector.collect().lights[0].assignment)
    def test_offline_or_idle_never_link(self):
        self.api.rows[A] = [runner(status="offline")]
        self.assertEqual(self.collector.collect().lights[0].state, "OFFLINE")
        self.assertFalse(any("/actions/runs?" in c for c in self.api.calls))
        self.api.rows[A] = [runner()]
        self.assertEqual(self.collector.collect().lights[0].state, "IDLE")
    def test_unavailable_inventory_is_unknown(self):
        self.collector.collect()
        self.api.rows[A] = None
        snapshot = self.collector.collect()
        self.assertEqual(snapshot.lights[0].state, "UNKNOWN")
        self.assertIsNone(snapshot.lights[0].assignment)
        self.assertEqual(snapshot.unavailable_repositories, 1)
    def test_contradictory_busy_and_idle_is_unknown(self):
        self.collector.collect()
        self.api.rows[A] = [runner()]
        self.assertEqual(self.collector.collect().lights[0].state, "UNKNOWN")
    def test_shared_runner_deduplicated(self):
        self.api.rows[B] = [runner(busy=True)]
        self.assertEqual(len(self.collector.collect().lights), 1)
        self.api.rows[B] = [runner()]
        self.assertEqual(self.collector.collect().lights[0].state, "UNKNOWN")
    def test_dynamic_inventory(self):
        self.api.rows[B] = [runner(i, f"Worker {i}") for i in range(2, 12)]
        self.assertEqual(len(self.collector.collect().lights), 11)
        self.api.rows[B] = []
        self.assertEqual(len(self.collector.collect().lights), 1)
    def test_incomplete_inventory_not_idle(self):
        self.collector.collect()
        self.api.rows[A] = [runner(), runner()]
        self.assertEqual(self.collector.collect().lights[0].state, "UNKNOWN")

class ApiTests(unittest.TestCase):
    def test_new_install_defaults_to_restricted_and_preserves_old_settings(self):
        from git_monitor.windows import limited_token_valid
        self.assertEqual(Settings.parse({}).auth_mode, "cli")
        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            self.assertEqual(load(directory).auth_mode, "limited")
            (directory / "settings.json").write_text(json.dumps({"repositories": [A]}), encoding="utf-8")
            self.assertEqual(load(directory).auth_mode, "cli")
            for mode in ("cli", "limited"):
                save(directory, Settings.parse({"auth_mode": mode, "repositories": [A]}))
                self.assertEqual(load(directory).auth_mode, mode)
        self.assertEqual(Settings.parse(Settings.parse({"auth_mode": "limited"}).mapping()).auth_mode, "limited")
        with self.assertRaises(ValueError):
            Settings.parse({"auth_mode": "automatic"})
        self.assertFalse(limited_token_valid("ghp_" + "A" * 40))
        self.assertTrue(limited_token_valid("github_pat_" + "A" * 80))
        self.assertNotIn("token", Settings().mapping())

    @unittest.skipUnless(os.name == "nt", "Windows Credential Manager integration")
    def test_native_credential_manager_roundtrip_and_isolation(self):
        from git_monitor.windows import store_limited_token, read_limited_token, forget_limited_token
        import secrets
        # Synthetic token, generated at runtime; no real GitHub access.
        token = "github_pat_" + secrets.token_hex(32)
        with tempfile.TemporaryDirectory(prefix="gm-credential-") as d:
            directory = Path(d) / "first"
            other = Path(d) / "second"
            directory.mkdir()
            other.mkdir()
            try:
                self.assertIsNone(read_limited_token(directory))
                store_limited_token(directory, token)
                self.assertEqual(read_limited_token(directory), token)
                self.assertIsNone(read_limited_token(other))
                self.assertFalse(list(directory.iterdir()))
                replacement = "github_pat_" + secrets.token_hex(32)
                store_limited_token(directory, replacement)
                self.assertEqual(read_limited_token(directory), replacement)
                forget_limited_token(directory)
                self.assertIsNone(read_limited_token(directory))
                forget_limited_token(directory)
            finally:
                forget_limited_token(directory)

    def test_restricted_api_allowlist_no_redirect_or_cli_fallback(self):
        from git_monitor.github import NoCredentialRedirect
        token = "github_pat_" + "A" * 80
        client = GhClient(threading.Event())
        client.auth_mode = "limited"
        endpoint = "repos/example/project/actions/runners"
        with patch.object(client, "_execute") as child, patch("git_monitor.github.urllib.request.build_opener") as opener:
            with self.assertRaisesRegex(Unavailable, "missing"):
                client.get(endpoint, time.monotonic() + 10)
            child.assert_not_called()
            opener.assert_not_called()
            client.limited_token = token
            opener.return_value.open.return_value = io.BytesIO(b'{"runners":[]}')
            self.assertEqual(client.get(endpoint, time.monotonic() + 10), {"runners": []})
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.github.com/" + endpoint)
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + token)
            self.assertIsInstance(opener.call_args.args[0], NoCredentialRedirect)
            with self.assertRaises(ValueError):
                client.get("repos/example/project/actions/secrets", time.monotonic() + 10)
            opener.return_value.open.side_effect = OSError("synthetic private diagnostic")
            with self.assertRaisesRegex(Unavailable, "^Restricted GitHub request failed"):
                client.get(endpoint, time.monotonic() + 10)
            child.assert_not_called()
        with self.assertRaisesRegex(Unavailable, "not forwarded"):
            NoCredentialRedirect().redirect_request(None, None, 302, "", {}, "https://other.invalid/")

    def test_missing_restricted_credential_does_not_use_cli(self):
        worker = Worker()
        try:
            with patch("git_monitor.worker.read_limited_token", return_value=None), patch.object(worker.client, "_execute") as child:
                settings = Settings.parse({"auth_mode": "limited", "repositories": [A]})
                self.assertTrue(worker.submit(Request("poll", 1, settings, Path("."))))
                result = worker.results.get(timeout=5)
                self.assertIn("no account fallback", result.error)
                child.assert_not_called()
        finally:
            worker.close()

    def test_monitor_cli_ignores_inherited_automation_credentials(self):
        client = GhClient(threading.Event())
        child = Mock()
        child.poll.return_value = 0
        child.returncode = 0
        with patch.dict(os.environ, {"GH_TOKEN": "fixture", "GITHUB_TOKEN": "fixture"}), patch("git_monitor.github.subprocess.Popen", return_value=child) as popen:
            client._execute(["fixture"], 5)
            env = popen.call_args.kwargs["env"]
            self.assertNotIn("GH_TOKEN", env)
            self.assertNotIn("GITHUB_TOKEN", env)


    def test_read_only_allowlist(self):
        self.assertTrue(allowed_endpoint(f"repos/{A}/actions/runners?per_page=100&page=1"))
        self.assertTrue(allowed_endpoint(f"repos/{A}/actions/jobs/17"))
        for value in ("--method", "https://example.com", "repos/a/../actions/runners",
                      f"repos/{A}/actions/runners/1", f"repos/{A}/actions/secrets"):
            self.assertFalse(allowed_endpoint(value))
    def test_discovery(self):
        self.assertEqual(discover_repositories(Provider()), (A, B))
    def test_page_integrity(self):
        class Bad:
            def get(self, endpoint, deadline):
                return {"runners": [runner()], "total_count": 3}
        with self.assertRaises(Unavailable):
            Budget(Bad()).pages(f"repos/{A}/actions/runners", "runners", require_complete=True)
    def test_executable_search_ignores_current_and_relative_directories(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            here = base / "working"
            trusted = base / "tools"
            here.mkdir()
            trusted.mkdir()
            name = "gh.exe" if os.name == "nt" else "gh"
            for directory in (here, trusted):
                candidate = directory / name
                candidate.write_bytes(b"fixture")
                candidate.chmod(0o700)
            old = Path.cwd()
            try:
                os.chdir(here)
                with patch.dict(os.environ, {"PATH": os.pathsep.join(("", ".", str(here)))}):
                    self.assertIsNone(find_gh(include_standard=False))
                with patch.dict(os.environ, {"PATH": os.pathsep.join((".", str(trusted)))}):
                    self.assertEqual(Path(find_gh(include_standard=False)), (trusted / name).resolve())
            finally:
                os.chdir(old)

    @unittest.skipUnless(os.name == "nt", "Windows install locations")
    def test_standard_cli_discovery_without_path(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / "GitHub CLI" / "gh.exe"
            exe.parent.mkdir()
            exe.write_bytes(b"fixture")
            with patch.dict(os.environ, {"PATH": "", "ProgramFiles": d}, clear=True):
                self.assertEqual(Path(find_gh()), exe.resolve())

    def test_login_is_explicit_and_does_not_inherit_automation_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d) / ("gh.exe" if os.name == "nt" else "gh")
            exe.write_bytes(b"fixture")
            child = Mock()
            child.poll.return_value = 0
            child.returncode = 0
            with patch.dict(os.environ, {"GH_TOKEN": "fixture", "GITHUB_TOKEN": "fixture"}), patch("git_monitor.github.subprocess.Popen", return_value=child) as popen:
                GhClient(threading.Event(), executable=str(exe)).login()
                args, kwargs = popen.call_args
                self.assertEqual(args[0][1:4], ["auth", "login", "--hostname"])
                self.assertIn("--web", args[0])
                self.assertFalse(kwargs["shell"])
                self.assertNotIn("GH_TOKEN", kwargs["env"])
                self.assertNotIn("GITHUB_TOKEN", kwargs["env"])
                child.wait.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows portable installation")
    def test_portable_cli_download_requires_matching_official_digest(self):
        with tempfile.TemporaryDirectory() as d:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as archive:
                archive.writestr("gh_test/bin/gh.exe", b"MZ-fixture")
                archive.writestr("../unrelated.txt", b"not extracted")
            payload = buf.getvalue()
            name = "gh_2.0.0_windows_amd64.zip"
            url = "https://github.com/cli/cli/releases/download/v2.0.0/" + name
            asset = dict(name=name, browser_download_url=url, size=len(payload),
                         digest="sha256:" + "0" * 64)
            meta = dict(tag_name="v2.0.0", assets=[asset])
            opener = Mock()
            def response(request, **kwargs):
                return io.BytesIO(json.dumps(meta).encode() if request.full_url.startswith("https://api.github.com/") else payload)
            opener.open.side_effect = response
            with patch("git_monitor.github.urllib.request.build_opener", return_value=opener):
                with self.assertRaisesRegex(Unavailable, "checksum"):
                    install_portable_cli(d, threading.Event())
                self.assertFalse(portable_cli_path(d).exists())
                asset["digest"] = "sha256:" + hashlib.sha256(payload).hexdigest()
                result = install_portable_cli(d, threading.Event())
                self.assertEqual(Path(result).read_bytes(), b"MZ-fixture")
                self.assertEqual(list(Path(result).parent.iterdir()), [Path(result)])
                self.assertFalse((Path(d) / "unrelated.txt").exists())

    def test_relative_executable_refused(self):
        client = GhClient(threading.Event(), executable="gh.exe")
        with self.assertRaisesRegex(Unavailable, "absolute"):
            client.get("repos/example/builds/actions/runners", time.monotonic() + 2)

    def test_oversized_child_output_refused(self):
        client = GhClient(threading.Event())
        with self.assertRaisesRegex(Unavailable, "exceeded"):
            client._execute([sys.executable, "-c",
                             "import sys; sys.stdout.buffer.write(b'x' * " + str(MAX_RESPONSE_BYTES + 1) + ")"], 5)

    def test_real_child_cancelled_and_reaped(self):
        stop = threading.Event()
        client = GhClient(stop)
        launched, errors = [], []
        real = subprocess.Popen
        started = threading.Event()
        def observe(*a, **kw):
            child = real(*a, **kw)
            launched.append(child)
            started.set()
            return child
        def run():
            try:
                client._execute([sys.executable, "-c", "import time; time.sleep(30)"], 10)
            except Cancelled:
                errors.append("cancelled")
        with patch("git_monitor.github.subprocess.Popen", side_effect=observe):
            thread = threading.Thread(target=run)
            thread.start()
            try:
                self.assertTrue(started.wait(5))
            finally:
                stop.set()
                thread.join(5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ["cancelled"])
        self.assertEqual(len(launched), 1)
        self.assertIsNotNone(launched[0].poll())
    def test_real_child_timeout_and_reaped(self):
        client = GhClient(threading.Event())
        with self.assertRaises(Unavailable):
            client._execute([sys.executable, "-c", "import time; time.sleep(30)"], 0.4)

class UiStatusTests(unittest.TestCase):
    def test_context_menu_readable_without_increasing_monitor_width(self):
        self.assertEqual(MENU_STYLE["font"], (theme.FONT, 13))
        self.assertEqual(MENU_HEADING_FONT, (theme.FONT, 14, "bold"))
        self.assertEqual(MENU_STYLE["background"], "#DACAF0")
        self.assertEqual(MENU_STYLE["foreground"], "#000000")
        self.assertEqual(MENU_STYLE["activeforeground"], "#000000")
        for fg, bg in (("foreground", "background"),
                       ("disabledforeground", "background"),
                       ("activeforeground", "activebackground")):
            self.assertGreaterEqual(theme.contrast(MENU_STYLE[fg], MENU_STYLE[bg]), 4.5)
        self.assertEqual(COMPACT_LABEL_CHARS, 12)
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display unavailable")
        try:
            root.withdraw()
            label = compact_runner_label(root)
            label.configure(text="Runner\nIDLE")
            label.pack()
            root.update_idletasks()
            width = root.winfo_reqwidth()
            menu = tk.Menu(root, tearoff=False, **MENU_STYLE)
            menu.add_command(label="Purge City Projects", state="disabled",
                             font=MENU_HEADING_FONT, foreground="#000000")
            menu.add_command(label="Setup / display options")
            root.update_idletasks()
            self.assertEqual(root.winfo_reqwidth(), width)
            self.assertEqual(menu.entrycget(0, "state"), "disabled")
        finally:
            root.destroy()


    def test_compact_runner_label_fixed_original_width_and_dpi_wrap(self):
        parent = Mock()
        with patch("git_monitor.ui.tkfont.Font") as font, patch("git_monitor.ui.tk.Label") as label:
            font.return_value.measure.return_value = 96
            self.assertIs(compact_runner_label(parent), label.return_value)
            font.return_value.measure.assert_called_once_with("0" * 12)
            self.assertEqual(COMPACT_LABEL_CHARS, 12)
            self.assertEqual(label.call_args.kwargs["width"], 12)
            self.assertEqual(label.call_args.kwargs["wraplength"], 96)
            self.assertEqual(label.call_args.kwargs["font"], (theme.FONT, 10, "bold"))

    def test_compact_label_width_stays_fixed_for_long_names_and_tags(self):
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display unavailable")
        try:
            root.withdraw()
            original = tk.Label(root, font=(theme.FONT, 10, "bold"), width=12,
                                text="Ledger\nIDLE")
            label = compact_runner_label(root)
            label.configure(text="Ledger\nIDLE")
            original.pack()
            label.pack()
            root.update_idletasks()
            width, height = label.winfo_reqwidth(), label.winfo_reqheight()
            self.assertEqual(width, original.winfo_reqwidth())
            full = "Long registered runner name with spaces\nWWW:WWWWWW"
            label.configure(text=full)
            root.update_idletasks()
            self.assertEqual(label.winfo_reqwidth(), width)
            self.assertGreater(label.winfo_reqheight(), height)
            self.assertEqual(label.cget("text"), full)
        finally:
            root.destroy()

    def test_credential_change_clears_desktop_and_phone_and_invalidates_generation(self):
        model = SimpleNamespace(generation=4, snapshot=object(), error="", next_poll=123,
                                mobile=Mock(), render=Mock(), schedule_tick=Mock())
        MonitorWindow.invalidate_access_snapshot(model, "Credential removed")
        self.assertEqual(model.generation, 5)
        self.assertIsNone(model.snapshot)
        self.assertEqual(model.error, "Credential removed")
        self.assertEqual(model.next_poll, 0)
        model.mobile.clear.assert_called_once()
        model.render.assert_called_once()
        model.schedule_tick.assert_called_once_with(0)

    def test_forgetting_active_token_invalidates_access_without_switching_mode(self):
        from git_monitor.ui import SettingsDialog
        app = SimpleNamespace(pending=False, settings=Settings(), directory=Path("."),
                              invalidate_access_snapshot=Mock())
        dialog = SimpleNamespace(app=app, window=Mock(), status=Mock())
        with patch("tkinter.messagebox.askyesno", return_value=True), patch("git_monitor.ui.forget_limited_token") as forget:
            SettingsDialog.remove_limited_token(dialog)
        forget.assert_called_once_with(app.directory)
        app.invalidate_access_snapshot.assert_called_once()
        self.assertEqual(app.settings.auth_mode, "limited")

    def test_failed_refresh_invalidates_old_status_immediately(self):
        model = SimpleNamespace(error="", snapshot=SimpleNamespace(captured_at=time.monotonic()),
                                settings=Settings())
        self.assertTrue(MonitorWindow.fresh(model))
        model.error = "Monitor refresh failed"
        self.assertFalse(MonitorWindow.fresh(model))
        model.error = ""
        model.snapshot.captured_at -= 360
        self.assertFalse(MonitorWindow.fresh(model))


    def test_close_reaps_worker_even_if_tk_was_destroyed(self):
        root, worker = Mock(), Mock()
        root.after_cancel.side_effect = tk.TclError("already destroyed")
        root.destroy.side_effect = tk.TclError("already destroyed")
        model = SimpleNamespace(closed=False, timer="timer", root=root, worker=worker)
        MonitorWindow.close(model)
        self.assertTrue(model.closed)
        worker.close.assert_called_once_with()
        MonitorWindow.close(model)
        worker.close.assert_called_once_with()


class UpdateTests(unittest.TestCase):
    def test_version_order_and_official_release_only(self):
        def row(version, draft=False, pre=True, url=None):
            tag = 'v' + version
            return dict(tag_name=tag, draft=draft, prerelease=pre, html_url=url or ('https://github.com/PurgeCityProjects/GitMonitor/releases/tag/' + tag), assets=[dict(name='GitMonitor-Setup.exe')])
        self.assertLess(version_key('0.1.0a9'), version_key('0.1.0a10'))
        self.assertLess(version_key('0.1.0rc1'), version_key('0.1.0'))
        releases = [row('0.1.0a5'), row('0.1.0a10'), row('0.2.0a1', draft=True), row('0.3.0a1', url='https://example.com/')]
        self.assertEqual(select_public_update(releases, '0.1.0a6')[0], '0.1.0a10')
        self.assertIsNone(select_public_update(releases, '0.1.0'))
        self.assertIsNone(select_public_update([row('0.1.0a5')], '0.1.0a6'))


class WorkerTests(unittest.TestCase):
    def test_idle_worker_close_without_polling(self):
        worker = Worker(lambda _: Provider())
        worker.close()
        self.assertFalse(worker.thread.is_alive())
    def test_single_worker_shutdown(self):
        worker = Worker(lambda _: Provider())
        try:
            self.assertTrue(worker.submit(Request("poll", 1, Settings.parse({"repositories":[A]}))))
            result = worker.results.get(timeout=5)
            self.assertEqual(result.generation, 1)
            self.assertFalse(result.error)
        finally:
            worker.close()
        self.assertFalse(worker.thread.is_alive())
        self.assertFalse(worker.submit(Request("poll", 2, Settings())))

class BrandTests(unittest.TestCase):
    def test_phone_access_default_and_persistence(self):
        self.assertFalse(Settings().mobile_enabled)
        self.assertTrue(Settings.parse({'mobile_enabled': True}).mobile_enabled)
        self.assertTrue(Settings.parse(Settings.parse({'mobile_enabled': True}).mapping()).mobile_enabled)
        with self.assertRaises(ValueError):
            Settings.parse({'mobile_enabled': 'yes'})
    def test_original_monitor_lamps(self):
        self.assertEqual(LAMP_COLORS['IDLE'], ('#39ff14', '#276323'))
        self.assertEqual(LAMP_COLORS['BUSY'], ('#ff303e', '#742531'))
        self.assertEqual(LAMP_COLORS['UNKNOWN'], ('#85808e', '#4a4056'))
    def test_dialog_center(self):
        w = Mock()
        w.winfo_reqwidth.return_value = 600
        w.winfo_reqheight.return_value = 500
        w.winfo_screenwidth.return_value = 1920
        w.winfo_screenheight.return_value = 1080
        theme.center(w)
        w.geometry.assert_called_once_with("+660+290")

    def test_canonical_palette(self):
        for key, value in {"Background":"#170A28", "Panel":"#482960",
                           "Outline":"#B8F27A", "Accent":"#F39ACD",
                           "Selection":"#83346C", "Text":"#FFFFFF"}.items():
            self.assertEqual(theme.COLORS[key], value)
        self.assertEqual(rgba(.30, .45), theme.rgb(theme.COLORS["Accent"])+(255,))
        self.assertEqual(rgba(.78, .76), theme.rgb(theme.COLORS["Outline"])+(255,))

    def test_readable_palette_and_shared_native_colors(self):
        for foreground, background in (("Text","Background"),("Text","Panel"),
            ("Text","Selection"),("Outline","Panel"),("Accent","Background"),
            ("Idle","Panel"),("Busy","Panel"),("Offline","Panel"),("Muted","Background")):
            with self.subTest(foreground=foreground,background=background):
                self.assertGreaterEqual(theme.contrast(theme.COLORS[foreground],theme.COLORS[background]),4.5)
        for name, color in theme.COLORS.items():
            r,g,b=theme.rgb(color)
            self.assertIn(f"Color {name} = Color.FromArgb({r}, {g}, {b});",theme.csharp())


class IconTests(unittest.TestCase):
    def test_multiresolution_icon(self):
        raw = icon_bytes()
        self.assertEqual(struct.unpack_from("<HHH", raw), (0, 1, 8))
        for i in range(8):
            w, h, _, _, _, bits, length, offset = struct.unpack_from("<BBBBHHII", raw, 6 + 16*i)
            self.assertEqual(w, h)
            self.assertEqual(bits, 32)
            self.assertLessEqual(offset + length, len(raw))

if __name__ == "__main__":
    unittest.main()
