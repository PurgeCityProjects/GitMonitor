"""Check exact runtime closure and reject obvious accidental private content."""
import ast
import hashlib
import json
import os
from pathlib import Path
import re

root = Path(__file__).resolve().parents[1]
runtime = root / "git_monitor"
modules = {p.stem: p for p in runtime.glob("*.py")}
roots = {"__init__", "__main__", "icon"}
reachable, pending = set(), list(roots)
forbidden = [
    r"gh[pousr]_[A-Za-z0-9]{25,}", r"github_pat_[A-Za-z0-9_]{25,}",
    r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
]
# Private deployment checks are provided by the qualification environment.
# The distributed source contains no workstation or repository identifiers.
forbidden.extend(json.loads(os.environ.get("GIT_MONITOR_PRIVATE_CHECKS", "[]")))
while pending:
    name = pending.pop()
    if name in reachable:
        continue
    path = modules[name]
    tree = ast.parse(path.read_bytes(), filename=str(path))
    compile(tree, str(path), "exec")
    reachable.add(name)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
            if node.module not in modules:
                raise RuntimeError("Unresolved runtime module: " + node.module)
            pending.append(node.module)
if reachable != modules.keys():
    raise RuntimeError(f"Unreachable runtime modules: {modules.keys() - reachable}")
for path in sorted(root.rglob("*")):
    if not path.is_file() or path.relative_to(root).parts[0] in (".git", "dist", "build", "data"):
        continue
    if path.suffix in (".ico", ".pyc"):
        continue
    data = path.read_bytes()
    text = data.decode("utf-8")
    if any(re.search(pattern, text) for pattern in forbidden):
        raise RuntimeError("Private identifier or secret-like value in " + str(path.relative_to(root)))
    print("CANDIDATE_FILE|" + path.relative_to(root).as_posix() + "|" + hashlib.sha256(data).hexdigest())
print("GIT_MONITOR_RUNTIME_CLOSURE_PASS|" + ",".join(sorted(reachable)))
print("GIT_MONITOR_STATIC_PRIVACY_CHECK_PASS|secret_patterns_and_configured_exclusions|not_full_security_audit")
