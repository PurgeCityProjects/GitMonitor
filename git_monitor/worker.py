"""Single owned worker: no overlapping refreshes or detached background tasks."""
from dataclasses import dataclass
import queue
import threading

from .github import GhClient, Cancelled, Unavailable, discover_repositories, install_portable_cli, check_public_update
from .monitor import Collector
from .windows import read_limited_token


@dataclass(frozen=True)
class Request:
    kind: str
    generation: int
    settings: object
    directory: object = None


@dataclass(frozen=True)
class Result:
    kind: str
    generation: int
    value: object = None
    error: str = ""


class Worker:
    def __init__(self, client_factory=GhClient):
        self.stop = threading.Event()
        self.requests = queue.Queue(maxsize=1)
        self.results = queue.Queue()
        self.client = client_factory(self.stop)
        self.thread = threading.Thread(target=self._run, name="GitMonitorPoller")
        self.thread.start()

    def submit(self, request):
        if self.stop.is_set():
            return False
        try:
            self.requests.put_nowait(request)
            return True
        except queue.Full:
            return False

    def _run(self):
        collector = None
        generation = None
        while not self.stop.is_set():
            request = self.requests.get()
            if request is None or self.stop.is_set():
                return
            try:
                if isinstance(self.client, GhClient):
                    self.client.executable = getattr(request.settings, "cli_path", "") or None
                    self.client.auth_mode = getattr(request.settings, "auth_mode", "cli")
                    self.client.limited_token = None
                    if self.client.auth_mode == "limited" and request.kind in ("poll", "discover"):
                        try:
                            self.client.limited_token = read_limited_token(request.directory)
                        except RuntimeError:
                            raise Unavailable("Restricted credential unavailable. Open Setup; no account fallback.") from None
                        if self.client.limited_token is None:
                            raise Unavailable("Restricted credential missing. Open Setup; no account fallback.")
                if request.kind == "update":
                    value = check_public_update(self.stop)
                elif request.kind == "install":
                    value = install_portable_cli(request.directory, self.stop)
                elif request.kind == "auth":
                    if getattr(self.client, "auth_mode", "cli") != "cli":
                        raise Unavailable("Select GitHub CLI mode to use browser sign-in.")
                    self.client.login()
                    value = discover_repositories(self.client)
                elif request.kind == "discover":
                    value = discover_repositories(self.client)
                elif request.kind == "poll":
                    if collector is None or generation != request.generation:
                        collector = Collector(self.client, request.settings)
                        generation = request.generation
                    else:
                        # Display-only changes preserve tracked jobs and alerts.
                        collector.settings = request.settings
                    value = collector.collect()
                else:
                    raise ValueError("Unsupported monitor request")
                result = Result(request.kind, request.generation, value)
            except Cancelled:
                return
            except Unavailable as exc:
                result = Result(request.kind, request.generation, error=str(exc))
            except Exception:
                result = Result(request.kind, request.generation, error="Monitor refresh failed")
            finally:
                if isinstance(self.client, GhClient):
                    self.client.limited_token = None
            if not self.stop.is_set():
                self.results.put(result)

    def close(self):
        self.stop.set()
        # Wake a sleeping worker without polling; if the queue is full it will
        # wake naturally and observe cancellation before processing the request.
        try:
            self.requests.put_nowait(None)
        except queue.Full:
            pass
        # Every GH process checks cancellation and is killed/reaped in finally.
        self.thread.join()
