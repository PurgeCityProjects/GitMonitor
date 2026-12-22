"""Persistent phone authentication for the read-only LAN companion.

Only a SHA-256 verifier is persisted. The reusable cookie and pairing code
are never written to disk or passed to the GitHub collector.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import threading

from .mobile_storage import ordinary

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST = re.compile(r"[a-f0-9]{64}")
COOKIE_MAX_AGE = 400 * 24 * 60 * 60
TRUST_FILENAME = "phone-trust-v1.json"
MAX_TRUST_BYTES = 1024


def _valid_record(record):
    """Accept exactly the existing version-one verifier schema."""
    if not isinstance(record, dict) or set(record) != {"schema", "digest"}:
        return False
    if type(record["schema"]) is not int or record["schema"] != 1:
        return False
    digest = record["digest"]
    return digest is None or (isinstance(digest, str) and DIGEST.fullmatch(digest) is not None)


class PhoneTrust:
    """Serialize one remembered phone and atomically persist its verifier.

    The caller verifies the private directory and supplies the native
    permissions check for new files. All verifier changes hold the lock.
    """

    def __init__(self, directory, prepare=None):
        self.directory = ordinary(Path(directory), True)
        self.prepare = prepare
        self.path = self.directory / TRUST_FILENAME
        self.lock = threading.Lock()
        self.digest = self._load_digest()

    def _load_digest(self):
        if not (self.path.exists() or self.path.is_symlink()):
            return None
        ordinary(self.path)
        with self.path.open("rb") as stream:
            raw = stream.read(MAX_TRUST_BYTES + 1)
        if len(raw) > MAX_TRUST_BYTES:
            raise RuntimeError("Invalid phone trust record.")
        try:
            record = json.loads(raw.decode("utf-8"))
            if not _valid_record(record):
                raise ValueError("Invalid verifier schema")
        except (ValueError, TypeError, KeyError):
            raise RuntimeError("Invalid phone trust record.") from None
        return record["digest"]

    def _save(self, digest):
        """Commit to disk before changing the authorized in-memory verifier."""
        ordinary(self.directory, True)
        if self.path.exists() or self.path.is_symlink():
            ordinary(self.path)
        temporary = self.directory / (".phone-trust-" + secrets.token_hex(16) + ".tmp")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if os.name == "nt":
            flags |= os.O_BINARY
        raw = json.dumps({"schema": 1, "digest": digest}, separators=(",", ":")).encode("ascii")
        # Exclusive creation is the ownership boundary. If a name collision
        # occurs, never remove the pre-existing unrelated file.
        fd = os.open(temporary, flags, 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if self.prepare is not None:
                self.prepare(temporary)
            os.replace(temporary, self.path)
            self.digest = digest
        finally:
            temporary.unlink(missing_ok=True)

    @staticmethod
    def verifier(token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return None
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def _matches(self, token):
        candidate = self.verifier(token)
        return (candidate is not None and self.digest is not None
                and hmac.compare_digest(candidate, self.digest))

    def remembered(self):
        with self.lock:
            return self.digest is not None

    def authorized(self, token):
        with self.lock:
            return self._matches(token)

    def pair(self):
        token = secrets.token_urlsafe(32)
        digest = self.verifier(token)
        if digest is None:
            raise RuntimeError("Phone token generation failed.")
        with self.lock:
            self._save(digest)
        return token

    def revoke(self, token=None):
        """Local owner can revoke unconditionally; a phone can revoke itself."""
        with self.lock:
            if token is not None and not self._matches(token):
                return False
            self._save(None)
            return True
