"""Verify each required icon size through the Windows resource decoder."""
import ctypes
import sys

user = ctypes.WinDLL("user32", use_last_error=True)
user.LoadImageW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
                            ctypes.c_int, ctypes.c_int, ctypes.c_uint)
user.LoadImageW.restype = ctypes.c_void_p
user.DestroyIcon.argtypes = (ctypes.c_void_p,)
for size in (16, 24, 32, 48, 64, 128, 256):
    handle = user.LoadImageW(None, sys.argv[1], 1, size, size, 0x10)
    if not handle:
        raise OSError("Native ICO decode failed", size)
    user.DestroyIcon(handle)
print("GIT_MONITOR_WINDOWS_ICON_PASS|16|24|32|48|64|128|256")
