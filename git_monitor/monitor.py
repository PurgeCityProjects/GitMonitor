"""Registration-first runner monitoring, independent of a particular project."""
from dataclasses import dataclass, replace
from collections import defaultdict
from datetime import datetime
import re
import time

from .github import Budget, Cancelled, Unavailable

ACTIVE = {"in_progress", "queued", "pending", "waiting", "requested"}
FAILURES = {"failure", "timed_out", "action_required", "startup_failure"}
TAG = re.compile(r"^\s*\[([A-Z0-9]{2,3}:[A-Z0-9]{2,6})\](?:\s|$)", re.I)


def positive(value):
    return type(value) is int and value > 0


def clean(value, limit=180):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


def process_tag(job, workflow):
    for value in (job, workflow):
        explicit = TAG.match(value)
        if explicit:
            return explicit.group(1).upper()
    words = re.findall(r"[A-Z0-9]+", job.upper() or workflow.upper())
    return ":".join((words[0][:3], words[-1][:6]))[:10] if len(words) > 1 else (
        words[0][:10] if words else "BUSY")


@dataclass(frozen=True)
class Runner:
    id: int
    name: str
    state: str
    repositories: tuple[str, ...]


@dataclass(frozen=True)
class Assignment:
    repository: str
    job_id: int
    run_id: int
    runner_id: int
    runner_name: str
    job: str
    workflow: str
    started_at: float | None = None

    @property
    def url(self):
        return f"https://github.com/{self.repository}/actions/runs/{self.run_id}/job/{self.job_id}"

    @property
    def tag(self):
        return process_tag(self.job, self.workflow)


@dataclass(frozen=True)
class Light:
    runner: Runner
    label: str
    state: str
    assignment: Assignment | None = None


@dataclass(frozen=True)
class Snapshot:
    lights: tuple[Light, ...]
    alerts: tuple[bool, ...]
    unavailable_repositories: int
    captured_at: float


def display_label(runner, settings):
    return settings.aliases.get(runner.name.casefold(), clean(runner.name, 60))


def relabel_snapshot(snapshot, settings):
    return replace(snapshot, lights=tuple(replace(light, label=display_label(light.runner, settings))
                                          for light in snapshot.lights))


def state_of(row):
    if row.get("status") == "offline":
        return "OFFLINE"
    if row.get("status") == "online":
        if row.get("busy") is True:
            return "BUSY"
        if row.get("busy") is False:
            return "IDLE"
    return "UNKNOWN"


def identity(row):
    if not isinstance(row, dict) or not positive(row.get("id")):
        raise Unavailable("Invalid runner identity")
    name = row.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 256:
        raise Unavailable("Invalid runner name")
    return row["id"], name.casefold()


def matches(row, key, run_id=None):
    return (isinstance(row, dict) and positive(row.get("id"))
            and positive(row.get("run_id")) and row.get("runner_id") == key[0]
            and isinstance(row.get("runner_name"), str)
            and row["runner_name"].casefold() == key[1]
            and (run_id is None or row["run_id"] == run_id))


class Collector:
    def __init__(self, api, settings, clock=time.monotonic):
        self.api = api
        self.settings = settings
        self.clock = clock
        self.known = {}
        self.tracked = {}
        self.pending = {}

    def _inventory(self, budget):
        observations = defaultdict(list)
        failed = set()
        for repo in self.settings.repositories:
            try:
                rows = budget.pages("repos/" + repo + "/actions/runners",
                                    "runners", require_complete=True)
                parsed = {}
                for row in rows:
                    key = identity(row)
                    if key in parsed:
                        raise Unavailable("Duplicate runner in inventory")
                    parsed[key] = row
                for key, row in parsed.items():
                    observations[key].append((repo, row["name"], state_of(row)))
            except Cancelled:
                raise
            except Unavailable:
                failed.add(repo)
        runners = {}
        for key, rows in observations.items():
            scopes = tuple(sorted({r[0] for r in rows}, key=str.casefold))
            states = {r[2] for r in rows}
            previous = self.known.get(key)
            # A shared runner's inaccessible prior scope is not proof of idle.
            obscured = previous and bool(set(previous.repositories) & failed)
            if obscured:
                scopes = tuple(sorted(set(scopes) | (set(previous.repositories) & failed), key=str.casefold))
            state = next(iter(states)) if len(states) == 1 and not obscured else "UNKNOWN"
            runners[key] = Runner(key[0], rows[0][1], state, scopes)
        for key, previous in self.known.items():
            if key not in runners and set(previous.repositories) & failed:
                runners[key] = Runner(previous.id, previous.name, "UNKNOWN", previous.repositories)
        self.known = runners
        for table in (self.tracked, self.pending):
            for key in set(table) - runners.keys():
                table.pop(key, None)
        return runners, failed

    @staticmethod
    def _assignment(repo, row, workflow):
        started = None
        try:
            stamp = datetime.fromisoformat(str(row.get("started_at")).replace("Z", "+00:00"))
            if stamp.tzinfo:
                started = stamp.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
        return Assignment(repo, row["id"], row["run_id"], row["runner_id"],
                          row["runner_name"], clean(row.get("name")), clean(workflow), started)

    def _refresh_tracked(self, budget, key, runner):
        job = self.tracked.get(key)
        if job is None:
            return runner.state, None
        try:
            row = budget.get(f"repos/{job.repository}/actions/jobs/{job.job_id}")
        except Cancelled:
            raise
        except Unavailable:
            return ("UNKNOWN" if runner.state == "IDLE" else runner.state), None
        if not matches(row, key, job.run_id) or row["id"] != job.job_id:
            self.tracked.pop(key, None)
            return ("UNKNOWN" if runner.state == "IDLE" else runner.state), None
        status = row.get("status")
        if status == "completed":
            self.tracked.pop(key, None)
            conclusion = row.get("conclusion")
            if conclusion == "success" or conclusion in FAILURES:
                self.pending[key] = self.pending.get(key, True) and conclusion == "success"
        elif status in ACTIVE:
            updated = self._assignment(job.repository, row, row.get("workflow_name") or job.workflow)
            self.tracked[key] = updated
            if runner.state == "IDLE":
                return "UNKNOWN", None
            if runner.state == "BUSY" and status == "in_progress":
                return "BUSY", updated
        else:
            self.tracked.pop(key, None)
        return runner.state, None

    def _find(self, budget, repo, keys):
        found = {}
        try:
            runs = budget.pages(f"repos/{repo}/actions/runs?status=in_progress",
                                "workflow_runs", limit=1)
        except Cancelled:
            raise
        except Unavailable:
            return found
        # Recent active runs only; no completed history and bounded job scans.
        for run in runs[:10]:
            if not isinstance(run, dict) or not positive(run.get("id")):
                continue
            try:
                jobs = budget.pages(f"repos/{repo}/actions/runs/{run['id']}/jobs",
                                    "jobs", limit=2)
            except Cancelled:
                raise
            except Unavailable:
                continue
            for row in jobs:
                if not isinstance(row, dict) or row.get("status") != "in_progress":
                    continue
                name = row.get("runner_name")
                if not isinstance(name, str) or not positive(row.get("runner_id")):
                    continue
                key = (row["runner_id"], name.casefold())
                if key in keys and matches(row, key, run["id"]):
                    assignment = self._assignment(repo, row, run.get("name"))
                    found.setdefault(key, assignment)
            if keys <= found.keys():
                break
        return found

    def collect(self):
        budget = Budget(self.api)
        runners, failed = self._inventory(budget)
        states, assignments = {}, {}
        missing = defaultdict(set)
        alerts = []
        for key, runner in runners.items():
            state, assignment = self._refresh_tracked(budget, key, runner)
            states[key] = state
            if assignment:
                assignments[key] = assignment
            elif state == "BUSY":
                for repo in runner.repositories:
                    if repo not in failed:
                        missing[repo].add(key)
            if state == "IDLE" and key in self.pending:
                alerts.append(self.pending.pop(key))
        for repo, keys in missing.items():
            remaining = keys - assignments.keys()
            if not remaining:
                continue
            found = self._find(budget, repo, remaining)
            assignments.update(found)
            self.tracked.update(found)
        lights = tuple(
            Light(runner, display_label(runner, self.settings),
                  states[key], assignments.get(key))
            for key, runner in sorted(runners.items(), key=lambda item: (item[1].name.casefold(), item[0][0]))
        )
        return Snapshot(lights, tuple(alerts), len(failed), self.clock())
