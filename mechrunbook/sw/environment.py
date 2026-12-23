"""Read file metadata only. Paths are never passed to a shell or COM."""

import os
from pathlib import Path

from .validation import local


def _version(path):
    if os.name != "nt":
        return None
    import ctypes as c
    # Win32 APIs inspect VERSIONINFO resources without executing the inspected PE.
    lib = c.WinDLL("version.dll", winmode=0x800)
    size = lib.GetFileVersionInfoSizeW
    size.argtypes = [c.c_wchar_p, c.c_void_p]
    size.restype = c.c_uint32
    fetch = lib.GetFileVersionInfoW
    fetch.argtypes = [c.c_wchar_p, c.c_uint32, c.c_uint32, c.c_void_p]
    fetch.restype = c.c_int
    query = lib.VerQueryValueW
    query.argtypes = [c.c_void_p, c.c_wchar_p, c.POINTER(c.c_void_p), c.POINTER(c.c_uint)]
    query.restype = c.c_int
    n = size(str(path), None)
    if not (0 < n <= 16*1024*1024):
        return None
    data = c.create_string_buffer(n)
    ptr, length = c.c_void_p(), c.c_uint()
    if not (fetch(str(path), 0, n, data)
            and query(data, "\\", c.byref(ptr), c.byref(length)) and length.value >= 16):
        return None
    fixed = c.cast(ptr, c.POINTER(c.c_uint32))
    if fixed[0] != 0xFEEF04BD:
        return None
    return ".".join(map(str, [fixed[2] >> 16, fixed[2] & 65535, fixed[3] >> 16, fixed[3] & 65535]))


def _candidates():
    if os.name != "nt":
        return
    import winreg
    key = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\SLDWORKS.exe"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            path = winreg.QueryValueEx(handle, "")[0]
            exe = Path(path.strip('"'))
            if exe.is_absolute() and exe.name.casefold()=="sldworks.exe":
                yield exe.parent
    except (OSError, AttributeError):
        pass
    key = r"SOFTWARE\SolidWorks\SOLIDWORKS 2023\Setup"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as handle:
            folder = Path(winreg.QueryValueEx(handle, "SolidWorks Folder")[0])
            if folder.is_absolute():
                yield folder
    except (OSError, TypeError):
        pass
    if default := os.environ.get("ProgramW6432", os.environ.get("ProgramFiles")):
        yield Path(default)/"SOLIDWORKS Corp"/"SOLIDWORKS"


def inspect_install(home):
    candidates = [local(home)] if home is not None else list(_candidates())
    records = []
    for folder in dict.fromkeys(candidates):
        try:
            folder = local(folder)
            exe = local(folder/"SLDWORKS.exe")
            dll = local(folder/"api"/"redist"/"SolidWorks.Interop.sldworks.dll")
            binary = exe.is_file()
            interop = dll.is_file()
            version = _version(exe) if binary else None
            iv = _version(dll) if interop else None
            matched = bool(version and iv and version.startswith("31.5.0.") and iv.startswith("31.5.0."))
            records.append(dict(home=str(folder), executable_found=binary, interop_found=interop,
                                file_version=version, interop_version=iv, metadata_match=matched))
        except (OSError, ValueError) as error:
            records.append(dict(home=str(folder), metadata_match=False, error=str(error)))
    return dict(available=any(x["metadata_match"] for x in records), candidates=records,
                target_file_version="31.5.0.x", windows=os.name=="nt", live_ready=False,
                scope="installation metadata only, no license, process or CAD checks")
