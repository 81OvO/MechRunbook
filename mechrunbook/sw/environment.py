"""Read file metadata only. Paths are never passed to a shell or COM."""

import os
import re
from pathlib import Path

from .validation import local, require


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


RECOMMENDED = ((2023, 5), (2024, 4))
APP_HELP = ("explicit local SLDWORKS.exe. Recommended releases include "
            + " and ".join(f"{year} SP{sp}" for year, sp in RECOMMENDED)
            + ". Other releases can be tried.")


def describe_version(version):
    """Translate a PE file revision to the annual SOLIDWORKS registry key."""
    year = sp = recommended = None
    if isinstance(version, str) and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){3}", version):
        major, minor, build, patch = map(int, version.split("."))
        # Revision 10 was 2001Plus. Never guess an annual settings key for
        # unknown metadata or fall back to a different installed release.
        if 3 <= major <= 9999-1992 and major != 10 and max(minor, build, patch) <= 65535:
            year, sp = major+1992, minor
            recommended = (year, sp) in RECOMMENDED
    return dict(file_version=version, year=year, service_pack=sp, recommended=recommended)


def application(app):
    """Read the selected executable independently of discovery order or defaults."""
    exe = local(app)
    require(exe.name.casefold()=="sldworks.exe" and exe.is_file(), "expected a local SLDWORKS.exe")
    info = describe_version(_version(exe))
    require(info["year"] is not None, "cannot identify the settings year from the selected SLDWORKS.exe")
    return info


def _registered(reg, view):
    access = reg.KEY_READ | view

    def read(key, value):
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, key, 0, access) as handle:
            text, kind = reg.QueryValueEx(handle, value)
        if not isinstance(text, str):
            return None
        if kind == reg.REG_EXPAND_SZ:
            text = reg.ExpandEnvironmentStrings(text)
        path = Path(text.strip().strip('"'))
        return path if path.is_absolute() else None

    try:
        exe = read(r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\SLDWORKS.exe", "")
        if exe and exe.name.casefold()=="sldworks.exe":
            yield exe.parent
    except (OSError, ValueError):
        pass
    base = r"SOFTWARE\SolidWorks"
    try:
        with reg.OpenKey(reg.HKEY_LOCAL_MACHINE, base, 0, access) as root:
            for i in range(reg.QueryInfoKey(root)[0]):
                try:
                    name = reg.EnumKey(root, i)
                    if re.fullmatch(r"SOLIDWORKS [0-9]{4}", name, re.IGNORECASE):
                        folder = read(base+"\\"+name+r"\Setup", "SolidWorks Folder")
                        if folder:
                            yield folder
                except (OSError, ValueError):
                    continue
    except OSError:
        pass


def _candidates():
    if os.name != "nt":
        return
    import winreg
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        yield from _registered(winreg, view)
    default = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles")
    if default and Path(default).is_absolute():
        yield Path(default)/"SOLIDWORKS Corp"/"SOLIDWORKS"


def inspect_install(home):
    """Inspect all registered installations or just one explicit directory/EXE."""
    if home is not None:
        path = local(home)
        candidates = [path if path.name.casefold()=="sldworks.exe" else path/"SLDWORKS.exe"]
    else:
        candidates = [folder/"SLDWORKS.exe" for folder in _candidates()]
    records = []
    for app in dict.fromkeys(candidates):
        row = dict(home=str(app.parent), app=str(app), metadata_match=None, exact_version_match=None)
        records.append(row)
        try:
            exe = local(app)
            row["executable_found"] = exe.is_file()
            app_info = describe_version(_version(exe) if row["executable_found"] else None)
            row.update(app_info)
            dll = local(exe.parent/"api"/"redist"/"SolidWorks.Interop.sldworks.dll")
            row.update(interop=str(dll), interop_found=dll.is_file())
            lib = describe_version(_version(dll) if row["interop_found"] else None)
            row.update(interop_version=lib["file_version"], interop_year=lib["year"],
                       interop_service_pack=lib["service_pack"])
            if None not in (app_info["year"], lib["year"]):
                row["metadata_match"] = all(app_info[key]==lib[key] for key in ("year", "service_pack"))
                row["exact_version_match"] = app_info["file_version"]==lib["file_version"]
        except (OSError, ValueError) as error:
            row["error"] = str(error)
    return dict(available=any(row["metadata_match"] is True for row in records), candidates=records,
                recommended_versions=[f"{year} SP{sp}" for year, sp in RECOMMENDED],
                windows=os.name=="nt", live_ready=False,
                scope="metadata only. Matching year and service pack do not verify API compatibility, licensing or runtime.")
