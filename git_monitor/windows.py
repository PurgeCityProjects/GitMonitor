"""Windows-only integration; no external dependencies."""
import ctypes
from ctypes import wintypes as W
import os
from array import array
from functools import lru_cache
import io
import math
import threading
import wave

APP_ID = "PurgeCityProjects.GitMonitor"


def enable_dpi_awareness():
    # Tk uses the system DPI for point fonts. Request it before creating any HWND.
    if os.name == "nt":
        try:
            ctypes.WinDLL("user32").SetProcessDPIAware()
        except (OSError, AttributeError):
            pass


def set_application_id():
    if os.name == "nt":
        shell = ctypes.WinDLL("shell32")
        fn = shell.SetCurrentProcessExplicitAppUserModelID
        fn.argtypes = (ctypes.c_wchar_p,)
        fn.restype = ctypes.c_long
        if fn(APP_ID) < 0:
            raise OSError("Windows application identity failed")


def native_topmost(root, enabled):
    """Apply Z-order only to our own HWND, without activating the window."""
    if os.name != "nt" or not root.winfo_ismapped():
        return False
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.GetAncestor.argtypes = (W.HWND, W.UINT)
    user.GetAncestor.restype = W.HWND
    user.GetWindowThreadProcessId.argtypes = (W.HWND, ctypes.POINTER(W.DWORD))
    user.GetWindowThreadProcessId.restype = W.DWORD
    user.SetWindowPos.argtypes = (W.HWND, W.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, W.UINT)
    user.SetWindowPos.restype = W.BOOL
    hwnd = user.GetAncestor(root.winfo_id(), 2)
    pid = W.DWORD()
    if not hwnd or not user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or pid.value != os.getpid():
        return False
    return bool(user.SetWindowPos(hwnd, -1 if enabled else -2, 0, 0, 0, 0,
                                  0x0002 | 0x0001 | 0x0010 | 0x0200))


class Singleton:
    """One instance per interactive Windows session; owned mutex is closed."""
    def __init__(self):
        self.handle = None
        self.kernel = None

    def __enter__(self):
        if os.name != "nt":
            return True
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateMutexW.argtypes = (ctypes.c_void_p, W.BOOL, ctypes.c_wchar_p)
        self.kernel.CreateMutexW.restype = W.HANDLE
        self.kernel.CloseHandle.argtypes = (W.HANDLE,)
        self.kernel.CloseHandle.restype = W.BOOL
        self.handle = self.kernel.CreateMutexW(None, False, "Local\\PurgeCityProjects.GitMonitor")
        error = ctypes.get_last_error()
        if not self.handle:
            raise OSError("Could not create Git Monitor singleton", error)
        return error != 183

    def __exit__(self, *args):
        if self.handle:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


# Original project-generated completion chirps; no sound recordings or samples.
SAMPLE_RATE = 24000

def _sweep(start_hz: float, end_hz: float, duration: float, amplitude: float,
           *, ledger: bool = False) -> array:
    count = int(SAMPLE_RATE * duration)
    output = array("h")
    phase = 0.0
    for index in range(count):
        progress = index / max(1, count - 1)
        if ledger:
            hz = start_hz + (end_hz - start_hz) * progress
            envelope = math.sin(math.pi * progress) ** 2
            value = math.sin(phase)
        else:
            hz = start_hz * (end_hz / start_hz) ** progress
            envelope = min(1.0, progress / 0.035) * (1.0 - progress) ** 2
            value = math.sin(phase) + 0.14 * math.sin(2.01 * phase)
        phase += 2 * math.pi * hz / SAMPLE_RATE
        volume = max(-0.95, min(0.95, amplitude * envelope * value))
        output.append(int(32767 * volume))
    return output

def wave_bytes(success: bool, mode: str = "pew") -> bytes:
    """Short, deterministic <=0.6-second mono PCM WAV."""
    if type(success) is not bool or mode not in ("pew", "ledger"):
        raise ValueError("Unsupported monitor sound")
    silence = array("h", [0] * int(SAMPLE_RATE * 0.06))
    if mode == "ledger":
        # Reproduction of Ledger cue_pcm's success_waddle/failure_squeak.
        start, end = (1000, 1600) if success else (1350, 850)
        pcm = _sweep(start, end, 0.16, 0.18, ledger=True)
        pcm.extend(silence)
        pcm.extend(_sweep(start, end, 0.16, 0.15, ledger=True))
    else:
        start, end = (1800, 450) if success else (1250, 300)
        pcm = _sweep(start, end, 0.24, 0.19)
        pcm.extend(silence)
        pcm.extend(_sweep(start * 1.15, end * 1.22, 0.14, 0.12))
    output = io.BytesIO()
    with wave.open(output, "wb") as result:
        result.setnchannels(1)
        result.setsampwidth(2)
        result.setframerate(SAMPLE_RATE)
        result.writeframes(pcm.tobytes())
    return output.getvalue()


@lru_cache(maxsize=4)
def _cached_cue(success, mode):
    return wave_bytes(success, mode)


_sound_busy = threading.Lock()


def _play_cue(success, mode):
    try:
        import winsound
        if mode == "system":
            winsound.MessageBeep(winsound.MB_OK if success else winsound.MB_ICONHAND)
        else:
            try:
                winsound.PlaySound(_cached_cue(success, mode), winsound.SND_MEMORY | winsound.SND_NODEFAULT)
            except (RuntimeError, OSError):
                winsound.MessageBeep(winsound.MB_OK if success else winsound.MB_ICONHAND)
    except (RuntimeError, OSError, ImportError):
        pass
    finally:
        _sound_busy.release()


def chime(success, mode="ledger"):
    """A short-lived sound task, never an idle audio worker or a blocking UI call."""
    if os.name != "nt" or mode not in ("ledger", "pew", "system") or not _sound_busy.acquire(blocking=False):
        return
    try:
        threading.Thread(target=_play_cue, args=(bool(success), mode), name="GitMonitorChime", daemon=True).start()
    except RuntimeError:
        _sound_busy.release()


# Windows Credential Manager: separate user-scoped credential per settings
# directory. No token in JSON, logs, argv or GitHub CLI configuration.
class _Credential(ctypes.Structure):
    _fields_ = [("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR),
                ("Comment", W.LPWSTR), ("LastWritten", W.FILETIME),
                ("CredentialBlobSize", W.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                ("Persist", W.DWORD), ("AttributeCount", W.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR)]


def limited_token_valid(token):
    import re
    # Format check, not permission verification; configure read-only scopes.
    return isinstance(token, str) and re.fullmatch(r"github_pat_[A-Za-z0-9_]{30,240}", token) is not None


def _credential_target(directory):
    import hashlib
    from pathlib import Path
    return APP_ID + ".Limited." + hashlib.sha256(str(Path(directory).resolve()).casefold().encode("utf-8")).hexdigest()


def _credential_api():
    if os.name != "nt":
        raise RuntimeError("Windows Credential Manager is unavailable.")
    api = ctypes.WinDLL("advapi32.dll", use_last_error=True, winmode=0x00000800)
    pointer = ctypes.POINTER(_Credential)
    api.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, ctypes.POINTER(pointer)]
    api.CredReadW.restype = W.BOOL
    api.CredWriteW.argtypes = [pointer, W.DWORD]
    api.CredWriteW.restype = W.BOOL
    api.CredDeleteW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD]
    api.CredDeleteW.restype = W.BOOL
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    return api


def read_limited_token(directory):
    api = _credential_api()
    credential = ctypes.POINTER(_Credential)()
    if not api.CredReadW(_credential_target(directory), 1, 0, ctypes.byref(credential)):
        if ctypes.get_last_error() == 1168:
            return None
        raise RuntimeError("Could not read the Git Monitor credential.")
    try:
        item = credential.contents
        if not 1 <= item.CredentialBlobSize <= 512 or not item.CredentialBlob:
            raise RuntimeError("Invalid Git Monitor credential.")
        try:
            token = ctypes.string_at(item.CredentialBlob, item.CredentialBlobSize).decode("ascii")
        except UnicodeError:
            raise RuntimeError("Invalid Git Monitor credential.") from None
        if not limited_token_valid(token):
            raise RuntimeError("Invalid Git Monitor credential.")
        return token
    finally:
        api.CredFree(credential)


def store_limited_token(directory, token):
    if not limited_token_valid(token):
        raise ValueError("Enter a fine-grained GitHub personal access token.")
    api = _credential_api()
    raw = token.encode("ascii")
    buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
    item = _Credential()
    item.Type = 1
    item.TargetName = _credential_target(directory)
    item.UserName = "Git Monitor"
    item.Persist = 2
    item.CredentialBlobSize = len(raw)
    item.CredentialBlob = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    try:
        if not api.CredWriteW(ctypes.byref(item), 0):
            raise RuntimeError("Could not save the Git Monitor credential.")
    finally:
        ctypes.memset(buffer, 0, len(raw))


def forget_limited_token(directory):
    api = _credential_api()
    if not api.CredDeleteW(_credential_target(directory), 1, 0) and ctypes.get_last_error() != 1168:
        raise RuntimeError("Could not remove the Git Monitor credential.")
