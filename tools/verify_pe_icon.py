"""Compare exact embedded Windows PE icon images with the intended ICO."""
import ctypes as C
from ctypes import wintypes as W
from pathlib import Path
import sys

def verify_exe(path, icon_path):
    # Read the actual PE resources as data. Explorer's extraction APIs can
    # depend on its desktop session, so they are not an installation gate.
    import struct
    from collections import Counter
    ico=Path(icon_path).read_bytes()
    reserved,kind,count=struct.unpack_from("<HHH",ico)
    if reserved!=0 or kind!=1 or count<2:
        raise RuntimeError("Expected the multi-resolution monitor ICO")
    expected=[]
    for i in range(count):
        w,h,colors,r,planes,bpp,size,offset=struct.unpack_from("<BBBBHHII",ico,6+16*i)
        if offset+size>len(ico) or not size:raise RuntimeError("Invalid ICO entry")
        expected.append((w,h,ico[offset:offset+size]))
    k=C.WinDLL("kernel32",use_last_error=True)
    k.LoadLibraryExW.argtypes=(C.c_wchar_p,C.c_void_p,W.DWORD)
    k.LoadLibraryExW.restype=C.c_void_p
    k.FreeLibrary.argtypes=(C.c_void_p,)
    k.FreeLibrary.restype=W.BOOL
    k.FindResourceW.argtypes=(C.c_void_p,C.c_void_p,C.c_void_p)
    k.FindResourceW.restype=C.c_void_p
    k.LoadResource.argtypes=(C.c_void_p,C.c_void_p)
    k.LoadResource.restype=C.c_void_p
    k.SizeofResource.argtypes=(C.c_void_p,C.c_void_p)
    k.SizeofResource.restype=W.DWORD
    k.LockResource.argtypes=(C.c_void_p,)
    k.LockResource.restype=C.c_void_p
    enum=C.WINFUNCTYPE(W.BOOL,C.c_void_p,C.c_void_p,C.c_void_p,C.c_ssize_t)
    k.EnumResourceNamesW.argtypes=(C.c_void_p,C.c_void_p,enum,C.c_ssize_t)
    k.EnumResourceNamesW.restype=W.BOOL
    module=k.LoadLibraryExW(str(path),None,0x22)
    if not module:raise OSError("Cannot map launcher PE resources",C.get_last_error())
    try:
        def resource(name,kind):
            name_arg=C.c_void_p(name) if isinstance(name,int) else C.cast(C.c_wchar_p(name),C.c_void_p)
            info=k.FindResourceW(module,name_arg,C.c_void_p(kind))
            if not info:raise RuntimeError("Missing icon resource "+str(name))
            length=k.SizeofResource(module,info)
            loaded=k.LoadResource(module,info)
            pointer=k.LockResource(loaded) if loaded else None
            if not length or not pointer:raise RuntimeError("Invalid icon resource")
            return C.string_at(pointer,length)
        names=[]
        @enum
        def collect(h,t,n,l):
            value=int(n or 0)
            names.append(value if value<=65535 else C.wstring_at(value))
            return True
        if not k.EnumResourceNamesW(module,C.c_void_p(14),collect,0) or not names:
            raise RuntimeError("PE contains no icon group")
        qualified=False
        for name in names:
            group=resource(name,14)
            reserved,kind,n=struct.unpack_from("<HHH",group)
            if reserved!=0 or kind!=1 or len(group)<6+14*n:continue
            embedded=[]
            for i in range(n):
                w,h,colors,r,planes,bpp,size,ident=struct.unpack_from("<BBBBHHIH",group,6+14*i)
                image=resource(ident,3)
                if len(image)!=size:raise RuntimeError("Embedded icon image length mismatch")
                embedded.append((w,h,image))
            if Counter(embedded)==Counter(expected):
                qualified=True
                print("GIT_MONITOR_EMBEDDED_ICON_PASS|exact_PE_resource_match|images="+str(n))
                break
        if not qualified:raise RuntimeError("PE icon does not match the intended ICO bytes")
    finally:
        k.FreeLibrary(module)

if __name__ == "__main__":
    verify_exe(Path(sys.argv[1]), Path(sys.argv[2]))
