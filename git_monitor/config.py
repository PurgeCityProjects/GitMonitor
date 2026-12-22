"""Validated, non-secret settings with atomic writes."""
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import tempfile

REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
MAX_REPOSITORIES = 12


def valid_repo(value):
    return (isinstance(value, str) and REPO.fullmatch(value) is not None
            and all(part not in (".", "..") for part in value.split("/")))


@dataclass(frozen=True)
class Settings:
    repositories: tuple[str, ...] = ()
    aliases: dict[str, str] = field(default_factory=dict)
    columns: int = 2
    refresh: int = 20
    always_on_top: bool = True
    sounds: bool = True
    cli_path: str = ""
    mobile_enabled: bool = False
    sound_mode: str = "ledger"
    auth_mode: str = "limited"

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Settings must be an object.")
        if set(data) - {"repositories", "aliases", "columns", "refresh",
                        "always_on_top", "sounds", "cli_path", "mobile_enabled", "sound_mode", "auth_mode"}:
            raise ValueError("Unrecognized settings field.")
        repos = data.get("repositories", [])
        if not isinstance(repos, list) or not all(valid_repo(r) for r in repos):
            raise ValueError("Repositories must have the form owner/repository.")
        unique = {}
        for repo in repos:
            unique.setdefault(repo.casefold(), repo)
        if len(unique) > MAX_REPOSITORIES:
            raise ValueError(f"Select at most {MAX_REPOSITORIES} repositories.")
        aliases = data.get("aliases", {})
        if not isinstance(aliases, dict) or len(aliases) > 500:
            raise ValueError("Aliases must be an object of runner names and labels.")
        clean = {}
        for key, value in aliases.items():
            if (not isinstance(key, str) or not key.strip() or len(key) > 256
                    or not isinstance(value, str) or not value.strip()
                    or len(value) > 60 or any(ord(c) < 32 for c in key + value)):
                raise ValueError("Invalid runner alias.")
            clean[key.casefold()] = value.strip()
        columns, refresh = data.get("columns", 2), data.get("refresh", 20)
        top, sounds = data.get("always_on_top", True), data.get("sounds", True)
        if type(columns) is not int or not 1 <= columns <= 6:
            raise ValueError("Columns must be an integer from 1 to 6.")
        if type(refresh) is not int or not 15 <= refresh <= 300:
            raise ValueError("Refresh must be 15–300 seconds.")
        if type(top) is not bool or type(sounds) is not bool:
            raise ValueError("Topmost and sounds must be true or false.")
        cli = data.get("cli_path", "")
        if (not isinstance(cli, str) or len(cli) > 4096 or any(ord(ch) < 32 for ch in cli)
                or (cli and (not Path(cli).is_absolute() or Path(cli).name.casefold() not in ("gh.exe", "gh")))):
            raise ValueError("Choose an absolute path to GitHub CLI.")
        mobile = data.get("mobile_enabled", False)
        if type(mobile) is not bool:
            raise ValueError("Phone access must be true or false.")
        sound_mode = data.get("sound_mode", "ledger")
        if not isinstance(sound_mode, str) or sound_mode not in ("ledger", "pew", "system"):
            raise ValueError("Choose a valid completion sound.")
        # Files written before restricted authentication existed used CLI.
        # Only a genuinely new installation (load with no file) defaults to limited.
        auth_mode = data.get("auth_mode", "cli")
        if auth_mode not in ("cli", "limited"):
            raise ValueError("Choose a valid GitHub authentication mode.")
        return cls(tuple(unique.values()), clean, columns, refresh, top, sounds, cli, mobile, sound_mode, auth_mode)

    def mapping(self):
        return dict(repositories=list(self.repositories), aliases=self.aliases,
                    columns=self.columns, refresh=self.refresh,
                    always_on_top=self.always_on_top, sounds=self.sounds, cli_path=self.cli_path,
                    mobile_enabled=self.mobile_enabled, sound_mode=self.sound_mode, auth_mode=self.auth_mode)


def default_directory():
    return Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "PurgeCityProjects" / "GitMonitor"


def load(directory):
    path = directory / "settings.json"
    if not path.exists():
        return Settings()
    if path.stat().st_size > 256 * 1024:
        raise ValueError("Settings file is too large.")
    return Settings.parse(json.loads(path.read_text(encoding="utf-8-sig")))


def save(directory, settings):
    validated = Settings.parse(settings.mapping())
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".settings-", dir=directory)
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(validated.mapping(), stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, directory / "settings.json")
    finally:
        temp.unlink(missing_ok=True)
