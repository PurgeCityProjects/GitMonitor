"""Read-only GitHub CLI adapter. One bounded child process per request."""
import json
import hashlib
import zipfile
import urllib.request
import urllib.parse
import os
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time

from .config import valid_repo
from .__init__ import __version__
from .windows import limited_token_valid


class Unavailable(RuntimeError):
    """Provider data could not be confirmed."""


class Cancelled(Unavailable):
    """The monitor is closing."""


_ENDPOINT = re.compile(
    r"repos/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/actions/"
    r"(?:runners|runs|runs/[1-9][0-9]*/jobs|jobs/[1-9][0-9]*)"
    r"(?:\?(?:status=in_progress&)?per_page=100&page=[1-9][0-9]*)?"
)
_DISCOVERY = re.compile(r"user/repos\?affiliation=owner,collaborator,organization_member&per_page=100&page=[1-9][0-9]*")


def allowed_endpoint(endpoint):
    match = _ENDPOINT.fullmatch(endpoint)
    return bool((match and valid_repo(match.group(1))) or _DISCOVERY.fullmatch(endpoint))


MAX_RESPONSE_BYTES = 8 * 1024 * 1024


def find_gh(include_standard=True):
    """Do not allow Windows executable search to prefer the working directory."""
    name = "gh.exe" if os.name == "nt" else "gh"
    cwd = Path.cwd().resolve()
    entries = os.environ.get("PATH", "").split(os.pathsep)
    if include_standard and os.name == "nt":
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(key):
                entries.append(str(Path(os.environ[key]) / "GitHub CLI"))
        if os.environ.get("LOCALAPPDATA"):
            base = Path(os.environ["LOCALAPPDATA"])
            entries += [str(base / "Programs" / "GitHub CLI"), str(base / "Microsoft" / "WinGet" / "Links")]
    for entry in entries:
        entry = os.path.expandvars(entry.strip('"'))
        if not entry:
            continue
        directory = Path(entry)
        if not directory.is_absolute():
            continue
        try:
            if directory.resolve() == cwd:
                continue
            candidate = directory / name
            if candidate.is_file() and (os.name == "nt" or os.access(candidate, os.X_OK)):
                return str(candidate.resolve(strict=True))
        except OSError:
            continue
    return None


def portable_cli_path(directory):
    return Path(directory).resolve() / "github-cli" / "gh.exe"


class OfficialReleaseRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if target.scheme != "https" or target.hostname not in {"github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"} or target.username or target.password:
            raise Unavailable("Unexpected GitHub release download redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def install_portable_cli(directory, stop):
    """User-requested download only, from the official release with its SHA-256 digest."""
    if os.name != "nt":
        raise Unavailable("Portable CLI installation is available on Windows only.")
    target = portable_cli_path(directory)
    if target.is_file():
        return str(target)
    opener = urllib.request.build_opener(OfficialReleaseRedirect())
    deadline = time.monotonic() + 180
    def read(url, limit):
        request = urllib.request.Request(url, headers={"User-Agent": "PurgeCityProjects-GitMonitor", "Accept": "application/octet-stream" if not url.startswith("https://api.github.com/") else "application/vnd.github+json"})
        with opener.open(request, timeout=15) as response:
            parts, size = [], 0
            while True:
                if stop.is_set():
                    raise Cancelled("Closed")
                if time.monotonic() > deadline:
                    raise Unavailable("GitHub CLI download timed out.")
                chunk = response.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise Unavailable("GitHub CLI download exceeded its size limit.")
                parts.append(chunk)
            return b"".join(parts)
    try:
        meta = json.loads(read("https://api.github.com/repos/cli/cli/releases/latest", 2 * 1024 * 1024))
        tag = meta.get("tag_name", "")
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag) or meta.get("draft") or meta.get("prerelease"):
            raise Unavailable("Could not identify an official stable GitHub CLI release.")
        name = f"gh_{tag[1:]}_windows_amd64.zip"
        asset = next((a for a in meta.get("assets", []) if a.get("name") == name), {})
        url = f"https://github.com/cli/cli/releases/download/{tag}/{name}"
        digest = asset.get("digest", "") or ""
        if asset.get("browser_download_url") != url or not re.fullmatch(r"sha256:[0-9a-fA-F]{64}", digest):
            raise Unavailable("The official release did not supply a verifiable SHA-256 digest.")
        maximum = 64 * 1024 * 1024
        size = asset.get("size", 0)
        if type(size) is not int or not 0 < size <= maximum:
            raise Unavailable("Invalid GitHub CLI release size.")
        raw = read(url, maximum)
        if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest[7:].lower():
            raise Unavailable("GitHub CLI download checksum mismatch; nothing installed.")
        import io
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            matches = [info for info in archive.infolist() if info.filename.rsplit("/", 1)[-1] == "gh.exe" and not info.is_dir()]
            if len(matches) != 1 or not 0 < matches[0].file_size <= 128 * 1024 * 1024:
                raise Unavailable("Unexpected GitHub CLI archive layout.")
            payload = archive.read(matches[0])
        if not payload.startswith(b"MZ"):
            raise Unavailable("GitHub CLI executable format did not match.")
        if stop.is_set():
            raise Cancelled("Closed")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.parent.is_symlink() or target.exists():
            raise Unavailable("Existing CLI destination was preserved.")
        fd, temporary = tempfile.mkstemp(prefix=".download-", dir=target.parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.rename(temporary, target)  # Windows refuses to overwrite an existing file.
        finally:
            Path(temporary).unlink(missing_ok=True)
        return str(target)
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise Unavailable("Could not download or verify the official GitHub CLI.") from exc


PUBLIC_RELEASES = "https://api.github.com/repos/PurgeCityProjects/GitMonitor/releases?per_page=20"
PUBLIC_RELEASE_PAGE = "https://github.com/PurgeCityProjects/GitMonitor/releases/tag/"


def version_key(value):
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"v?([0-9]{1,4})\.([0-9]{1,4})\.([0-9]{1,4})(?:(a|b|rc)([0-9]{1,4}))?", value)
    if not match:
        return None
    major, minor, patch, stage, number = match.groups()
    return (int(major), int(minor), int(patch), {"a": 0, "b": 1, "rc": 2, None: 3}[stage], int(number or 0))


def select_public_update(releases, current=__version__):
    """Only newer, non-draft releases from the official public repository."""
    installed = version_key(current)
    if installed is None or not isinstance(releases, list):
        return None
    best = None
    for row in releases:
        if not isinstance(row, dict) or row.get("draft") is not False:
            continue
        tag = row.get("tag_name")
        key = version_key(tag)
        if key is None or key <= installed or not tag.startswith("v"):
            continue
        if installed[3] == 3 and (row.get("prerelease") or key[3] != 3):
            continue
        url = PUBLIC_RELEASE_PAGE + tag
        if row.get("html_url") != url:
            continue
        assets = row.get("assets")
        if not isinstance(assets, list) or not any(isinstance(a, dict) and a.get("name") == "GitMonitor-Setup.exe" for a in assets):
            continue
        if best is None or key > best[0]:
            best = (key, tag[1:], url)
    return best[1:] if best else None


def check_public_update(stop):
    """One small unauthenticated request; never executes downloaded code."""
    if stop.is_set():
        raise Cancelled("Closed")
    request = urllib.request.Request(PUBLIC_RELEASES, headers={"User-Agent": "PurgeCityProjects-GitMonitor", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.build_opener(OfficialReleaseRedirect()).open(request, timeout=5) as response:
            data = response.read(2 * 1024 * 1024 + 1)
        if stop.is_set():
            raise Cancelled("Closed")
        if len(data) > 2 * 1024 * 1024:
            raise Unavailable("Release information exceeded its size limit.")
        return select_public_update(json.loads(data))
    except (OSError, ValueError) as exc:
        raise Unavailable("Could not check for Git Monitor updates.") from exc


class NoCredentialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise Unavailable("GitHub API redirected; credential was not forwarded.")


class GhClient:
    def __init__(self, stop: threading.Event, executable=None, timeout=8):
        self.stop = stop
        self.executable = executable
        self.timeout = timeout
        self.auth_mode = "cli"
        self.limited_token = None

    def _execute(self, command, seconds):
        if self.stop.is_set():
            raise Cancelled("Closed")
        if seconds <= 0:
            raise Unavailable("Refresh time budget exceeded")
        env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_PAGER="cat",
                   GIT_TERMINAL_PROMPT="0", NO_COLOR="1",
                   GH_NO_UPDATE_NOTIFIER="1", GH_NO_EXTENSION_UPDATE_NOTIFIER="1")
        # Explicitly chosen desktop account, never inherited CI tokens.
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"):
            env.pop(key, None)
        # File-backed stdout bounds memory usage and cannot block on a full
        # pipe or on an inherited pipe in a descendant. Discard diagnostics:
        # they may contain sensitive provider details. The temporary file is
        # closed and removed on success, error, timeout and cancellation.
        with tempfile.TemporaryFile(mode="w+b") as output:
            try:
                child = subprocess.Popen(
                    command, stdin=subprocess.DEVNULL, stdout=output,
                    stderr=subprocess.DEVNULL, env=env, shell=False,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                    if os.name == "nt" else 0,
                )
            except OSError as exc:
                raise Unavailable("GitHub CLI could not start") from exc
            deadline = time.monotonic() + seconds
            try:
                while True:
                    if self.stop.is_set():
                        raise Cancelled("Closed")
                    if os.fstat(output.fileno()).st_size > MAX_RESPONSE_BYTES:
                        raise Unavailable("GitHub response exceeded the local limit")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise Unavailable("GitHub CLI request timed out")
                    if child.poll() is not None:
                        break
                    self.stop.wait(min(0.05, remaining))
                if child.returncode != 0:
                    raise Unavailable("GitHub API request failed; check access or sign-in")
                output.seek(0)
                stdout = output.read(MAX_RESPONSE_BYTES + 1)
                if len(stdout) > MAX_RESPONSE_BYTES:
                    raise Unavailable("GitHub response exceeded the local limit")
                return stdout
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait()

    def login(self):
        """Explicit user-initiated browser login; CLI owns credential storage."""
        executable = self.executable or find_gh()
        if not executable:
            raise Unavailable("Install or locate GitHub CLI first.")
        path = Path(executable)
        if not path.is_absolute() or not path.is_file() or path.name.casefold() not in ("gh.exe", "gh"):
            raise Unavailable("Choose a valid GitHub CLI executable.")
        if self.stop.is_set():
            raise Cancelled("Closed")
        env = dict(os.environ)
        # Do not inherit automation tokens into an interactive account login.
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN", "GH_PROMPT_DISABLED"):
            env.pop(key, None)
        try:
            child = subprocess.Popen([str(path.resolve()), "auth", "login", "--hostname", "github.com",
                                      "--web", "--clipboard", "--skip-ssh-key"], shell=False, env=env,
                                     creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0)
        except OSError as exc:
            raise Unavailable("Could not start GitHub sign-in.") from exc
        deadline = time.monotonic() + 300
        try:
            while child.poll() is None:
                if self.stop.wait(.1):
                    raise Cancelled("Closed")
                if time.monotonic() >= deadline:
                    raise Unavailable("Sign-in timed out. Try again.")
            if child.returncode:
                raise Unavailable("Sign-in did not complete. Try again.")
        finally:
            if child.poll() is None:
                child.kill()
            child.wait()

    def _get_limited(self, endpoint, deadline):
        if not limited_token_valid(self.limited_token):
            raise Unavailable("Restricted GitHub credential missing. Open Setup; no account fallback.")
        seconds = min(self.timeout, deadline - time.monotonic())
        if self.stop.is_set():
            raise Cancelled("Closed")
        if seconds <= 0:
            raise Unavailable("Refresh time budget exceeded")
        request = urllib.request.Request("https://api.github.com/" + endpoint, method="GET",
            headers={"User-Agent": "PurgeCityProjects-GitMonitor", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "Authorization": "Bearer " + self.limited_token})
        try:
            with urllib.request.build_opener(NoCredentialRedirect()).open(request, timeout=seconds) as response:
                chunks, size = [], 0
                while True:
                    if self.stop.is_set():
                        raise Cancelled("Closed")
                    if time.monotonic() >= deadline:
                        raise Unavailable("Refresh time budget exceeded")
                    chunk = response.read1(65536) if hasattr(response, "read1") else response.read(65536)
                    if not chunk:
                        break
                    size += len(chunk)
                    if size > MAX_RESPONSE_BYTES:
                        raise Unavailable("GitHub response exceeded the local limit")
                    chunks.append(chunk)
            return json.loads(b"".join(chunks))
        except (OSError, ValueError, UnicodeError):
            raise Unavailable("Restricted GitHub request failed; check permissions, expiry and access.") from None

    def get(self, endpoint, deadline):
        if not isinstance(endpoint, str) or not allowed_endpoint(endpoint):
            raise ValueError("Unsupported GitHub API endpoint")
        if self.auth_mode == "limited":
            return self._get_limited(endpoint, deadline)
        executable = self.executable or find_gh()
        if not executable:
            raise Unavailable("GitHub CLI was not found. Open Setup to install or locate it.")
        if not Path(executable).is_absolute():
            raise Unavailable("GitHub CLI must use an absolute executable path")
        executable = str(Path(executable).resolve())
        if os.name == "nt" and Path(executable).suffix.casefold() != ".exe":
            raise Unavailable("An executable GitHub CLI is required")
        raw = self._execute(
            [executable, "api", "--hostname", "github.com", "--method", "GET", endpoint],
            min(self.timeout, deadline - time.monotonic()),
        )
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            raise Unavailable("Invalid GitHub JSON") from exc


class Budget:
    """Per-refresh request and elapsed-time limits, including pagination."""
    def __init__(self, api, requests=60, seconds=35):
        self.api = api
        self.remaining = requests
        self.deadline = time.monotonic() + seconds

    def get(self, endpoint):
        if self.remaining <= 0 or time.monotonic() >= self.deadline:
            raise Unavailable("Refresh budget exhausted")
        self.remaining -= 1
        return self.api.get(endpoint, self.deadline)

    def pages(self, endpoint, key=None, limit=5, require_complete=False):
        result = []
        total = None
        for number in range(1, limit + 1):
            separator = "&" if "?" in endpoint else "?"
            payload = self.get(f"{endpoint}{separator}per_page=100&page={number}")
            rows = payload if key is None else payload.get(key) if isinstance(payload, dict) else None
            if not isinstance(rows, list) or len(rows) > 100:
                raise Unavailable("Invalid GitHub page")
            if key and isinstance(payload, dict) and "total_count" in payload:
                count = payload["total_count"]
                if type(count) is not int or count < 0 or (total is not None and count != total):
                    raise Unavailable("GitHub inventory changed during pagination")
                total = count
            result.extend(rows)
            if (total is not None and len(result) >= total) or len(rows) < 100:
                if total is not None and len(result) != total:
                    raise Unavailable("Incomplete GitHub inventory")
                return result
        if require_complete:
            raise Unavailable("Repository exceeds the discovery page limit")
        return result


def discover_repositories(api):
    budget = Budget(api, requests=5, seconds=30)
    rows = budget.pages("user/repos?affiliation=owner,collaborator,organization_member",
                        limit=5, require_complete=True)
    repos = {}
    for row in rows:
        name = row.get("full_name") if isinstance(row, dict) else None
        if valid_repo(name):
            repos.setdefault(name.casefold(), name)
    return tuple(sorted(repos.values(), key=str.casefold))
