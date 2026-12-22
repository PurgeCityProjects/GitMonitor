"""Private phone storage and Windows access-control boundaries.

This module owns path validation, private directory creation and verification.
Existing paths are checked, never silently repaired. Only newly generated
files may acquire current-user ownership after ACL verification.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess


def command(args, timeout=15):
    """Run a bounded native command without a shell or diagnostic leakage."""
    return subprocess.run(
        [str(arg) for arg in args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ).stdout


def system_exe(name: str) -> Path:
    return Path(os.environ["SystemRoot"]) / "System32" / name


def ordinary(path: Path, directory: bool = False) -> Path:
    """Reject symlinks and Windows reparse points anywhere in the path."""
    for component in (*reversed(path.parents), path):
        stat = component.lstat()
        if component.is_symlink() or getattr(stat, "st_file_attributes", 0) & 1024:
            raise RuntimeError("Redirected mobile path.")
    if not (path.is_dir() if directory else path.is_file()):
        raise RuntimeError("Invalid mobile path.")
    return path

# Paths arrive in child-only JSON environment data, not interpolated source.
# The same ACL predicate runs before and after any allowed ownership change.
_WINDOWS_ACL_CHECK = r"""
$ErrorActionPreference = 'Stop'
$me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$items = ConvertFrom-Json -InputObject $env:GM_ACL_ITEMS

function Assert-PrivateAccess($acl, $protected) {
    if ($protected -and -not $acl.AreAccessRulesProtected) {
        Write-Output 'INHERITED_ACL'
        throw 'Inherited directory ACL'
    }
    $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
    $mine = $false
    foreach ($rule in $rules) {
        if ($rule.AccessControlType -ne 'Allow') { continue }
        $sid = $rule.IdentityReference.Value
        if ($sid -notin @($me, 'S-1-5-18')) {
            Write-Output 'UNEXPECTED_GRANT'
            throw 'Unexpected access grant'
        }
        if ($sid -eq $me) { $mine = $true }
    }
    if (-not $mine) {
        Write-Output 'OWNER_ACCESS_MISSING'
        throw 'Owner access missing'
    }
}

foreach ($item in $items) {
    $acl = Get-Acl -LiteralPath $item.path
    Assert-PrivateAccess $acl $item.protected
    if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me) {
        if (-not $item.new) {
            Write-Output 'OWNER_MISMATCH'
            throw 'Owner mismatch'
        }
        # Only newly created files may normalize their default owner.
        $acl.SetOwner([Security.Principal.SecurityIdentifier]::new($me))
        Set-Acl -LiteralPath $item.path -AclObject $acl
        $acl = Get-Acl -LiteralPath $item.path
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $me) {
            Write-Output 'OWNER_MISMATCH'
            throw 'Owner mismatch'
        }
        Assert-PrivateAccess $acl $item.protected
    }
}
Write-Output 'PRIVATE_ACL_OK'
"""

_ACL_FAILURES = {
    b"OWNER_MISMATCH": "owner mismatch",
    b"INHERITED_ACL": "inherited directory ACL",
    b"UNEXPECTED_GRANT": "unexpected access grant",
    b"OWNER_ACCESS_MISSING": "owner access missing",
}


def verify_private_paths(paths, protected=(), new=False):
    """Require current-user ownership and private access.

    Only pass new=True for paths just created by this process. Existing
    directories and files are never silently re-owned or granted access.
    """
    paths = tuple(paths)
    for path in paths:
        ordinary(path, path.is_dir())
    if os.name != "nt":
        for path in paths:
            stat = path.stat()
            if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
                raise RuntimeError("Phone key/trust permissions are not private.")
        return

    items = [
        {"path": str(path), "protected": path in protected, "new": new}
        for path in paths
    ]
    env = dict(os.environ, GM_ACL_ITEMS=json.dumps(items))
    ps = system_exe("WindowsPowerShell") / "v1.0" / "powershell.exe"
    try:
        result = subprocess.run(
            [str(ps), "-NoProfile", "-NonInteractive", "-Command", _WINDOWS_ACL_CHECK],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.stdout.strip() != b"PRIVATE_ACL_OK":
            raise RuntimeError("Phone ACL verification failed.")
    except (OSError, subprocess.SubprocessError) as exc:
        # Only allow fixed diagnostic codes, not paths, SIDs or child output.
        output = getattr(exc, "stdout", None)
        code = output.strip() if isinstance(output, bytes) else b""
        reason = _ACL_FAILURES.get(code, "Windows ACL operation failed")
        raise RuntimeError(
            "Phone key/trust permissions are not private (" + reason + "); access refused."
        ) from None


def create_private_windows_directory(path):
    """Create a new directory with an exact protected DACL, atomically.

    Editing an inherited/default ACL with icacls /grant:r replaces grants
    only for the specified identities; unrelated explicit grants may survive.
    CreateDirectoryW receives a complete security descriptor instead.
    """
    import csv
    import ctypes
    from ctypes import wintypes as W
    raw=command([system_exe("whoami.exe"),"/user","/fo","csv","/nh"]).decode("utf-8",errors="replace")
    sid=list(csv.reader(raw.splitlines()))[0][-1].strip()
    if not re.fullmatch(r"S-1-[0-9-]+",sid):raise RuntimeError("Local owner identity unavailable.")
    adv=ctypes.WinDLL("advapi32.dll",use_last_error=True,winmode=0x00000800)
    kernel=ctypes.WinDLL("kernel32.dll",use_last_error=True,winmode=0x00000800)

    class SecurityAttributes(ctypes.Structure):
        _fields_=[("nLength",W.DWORD),("lpSecurityDescriptor",ctypes.c_void_p),("bInheritHandle",W.BOOL)]

    convert=adv.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes=[W.LPCWSTR,W.DWORD,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(W.ULONG)]
    convert.restype=W.BOOL
    create=kernel.CreateDirectoryW
    create.argtypes=[W.LPCWSTR,ctypes.POINTER(SecurityAttributes)]
    create.restype=W.BOOL
    free=kernel.LocalFree
    free.argtypes=[ctypes.c_void_p]
    free.restype=ctypes.c_void_p
    # Protected DACL: only the current user and SYSTEM receive inheritable
    # full control. The owner is explicitly the user, even when elevated.
    sddl="O:"+sid+"D:P(A;OICI;FA;;;"+sid+")(A;OICI;FA;;;SY)"
    descriptor=ctypes.c_void_p()
    if not convert(sddl,1,ctypes.byref(descriptor),None):
        raise RuntimeError("Could not create private directory security descriptor.")
    try:
        attributes=SecurityAttributes(ctypes.sizeof(SecurityAttributes),descriptor,False)
        if not create(str(path),ctypes.byref(attributes)):
            raise RuntimeError("Could not create new private phone directory (Windows error "+str(ctypes.get_last_error())+").")
    finally:
        free(descriptor)

def private_folder(path: Path) -> None:
    """Create a private directory, or verify an existing one without changes."""
    if path.exists() or path.is_symlink():
        ordinary(path,True)
        verify_private_paths((path,),(path,))
        return
    ordinary(path.parent,True)
    if os.name=="nt":
        create_private_windows_directory(path)
    else:
        path.mkdir(mode=0o700)
        os.chmod(path,0o700)
    # No ownership repair or replacement of an existing ACL. Native creation
    # either installed the requested descriptor or we refuse to use it.
    verify_private_paths((path,),(path,))

def prepare_new_trust_file(path: Path) -> None:
    """Check a newly created temporary trust file before atomic promotion."""
    verify_private_paths((path,), new=True)

