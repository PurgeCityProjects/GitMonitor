"""One remembered phone for the existing read-only private Git Monitor.
The owner-only mobile directory stores only a SHA-256 verifier, never a
reusable session token or a pairing code. No credentials enter the collector.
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

TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST=re.compile(r"[a-f0-9]{64}")
COOKIE_MAX_AGE=400*24*60*60

def ordinary(path, directory=False):
    for p in (*reversed(path.parents),path):
        st=p.lstat()
        if p.is_symlink() or getattr(st,"st_file_attributes",0)&1024:
            raise RuntimeError("Redirected phone trust path.")
    if not (path.is_dir() if directory else path.is_file()):
        raise RuntimeError("Invalid phone trust path.")
    return path

class PhoneTrust:
    """The caller creates the directory using its existing owner-only ACL."""
    def __init__(self,directory,prepare=None):
        self.directory=ordinary(Path(directory),True)
        self.prepare=prepare
        self.path=self.directory/"phone-trust-v1.json"
        self.lock=threading.Lock()
        self.digest=None
        if self.path.exists() or self.path.is_symlink():
            ordinary(self.path)
            if self.path.stat().st_size>1024:
                raise RuntimeError("Invalid phone trust record.")
            try:
                obj=json.loads(self.path.read_text(encoding="utf-8"))
                if (not isinstance(obj,dict) or set(obj)!={"schema","digest"} or
                    type(obj["schema"]) is not int or obj["schema"]!=1 or
                    (obj["digest"] is not None and
                     (not isinstance(obj["digest"],str) or not DIGEST.fullmatch(obj["digest"])))):
                    raise ValueError()
            except (ValueError,TypeError,KeyError) as exc:
                raise RuntimeError("Invalid phone trust record.") from exc
            self.digest=obj["digest"]
    def _save(self,digest):
        ordinary(self.directory,True)
        if self.path.exists() or self.path.is_symlink():ordinary(self.path)
        tmp=self.directory/(".phone-trust-"+secrets.token_hex(16)+".tmp")
        try:
            raw=json.dumps({"schema":1,"digest":digest},separators=(",",":")).encode("ascii")
            fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_BINARY if os.name=="nt" else os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as f:
                f.write(raw);f.flush();os.fsync(f.fileno())
            if self.prepare is not None:self.prepare(tmp)
            os.replace(tmp,self.path)
            self.digest=digest
        finally:
            tmp.unlink(missing_ok=True)
    @staticmethod
    def verifier(token):
        if not isinstance(token,str) or not TOKEN.fullmatch(token):return None
        return hashlib.sha256(token.encode("ascii")).hexdigest()
    def _matches(self,token):
        candidate=self.verifier(token)
        return candidate is not None and self.digest is not None and hmac.compare_digest(candidate,self.digest)
    def remembered(self):
        with self.lock:return self.digest is not None
    def authorized(self,token):
        with self.lock:return self._matches(token)
    def pair(self):
        token=secrets.token_urlsafe(32)
        digest=self.verifier(token)
        if digest is None:raise RuntimeError("Phone token generation failed.")
        with self.lock:self._save(digest)
        return token
    def revoke(self,token=None):
        """Local owner can revoke unconditionally; a phone can revoke itself."""
        with self.lock:
            if token is not None and not self._matches(token):return False
            self._save(None)
            return True
