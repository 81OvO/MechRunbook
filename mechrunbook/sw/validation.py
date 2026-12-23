"""Strict request fields and local-file policy for offline preparation."""

import os
from pathlib import Path, PureWindowsPath
import re
import stat

from ..units import finite


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fields(obj, *keys):
    require(type(obj) is dict and obj.keys() == set(keys), "expected exactly " + ", ".join(keys))


def number(value, name, low, high):
    result = float(finite(value, name))
    require(low <= result <= high, f"{name} outside [{low}, {high}]")
    return result


def identifier(value):
    require(type(value) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", value)
            and not PureWindowsPath(value).is_reserved(),
            "expected an ASCII identifier, 1 to 48 characters, starting with a letter")
    return value


def local(path):
    """Check each existing component before following it. Require trusted local directories."""
    require(isinstance(path, (str, os.PathLike)) and str(path).strip(), "empty path")
    p = Path(path)
    require(not (p.drive and not p.root), "drive-relative paths are not supported")
    q = p.absolute()
    require(not q.drive.startswith("\\") and not str(path).startswith(("\\\\","//")),
            "only local paths are supported")
    if os.name == "nt":
        import ctypes
        drive = ctypes.WinDLL("kernel32.dll", winmode=0x800).GetDriveTypeW
        drive.argtypes = [ctypes.c_wchar_p]
        drive.restype = ctypes.c_uint
        require(drive(q.anchor) == 3, "fixed local disk required")
    current = Path(q.anchor)
    for item in q.parts[1:]:
        if item == "..":
            current = current.parent
            continue
        require(item == item.rstrip(" .") and not any(c in item for c in ':<>|?*"')
                and not PureWindowsPath(item).is_reserved(), "unsafe file or directory name")
        current /= item
        try:
            details = current.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(details.st_mode) and
                not getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "symlink or reparse point in path")
    return current.resolve(strict=False)


def new_output(out):
    target = local(out)
    if target.exists() or target.is_symlink():
        raise FileExistsError("choose a new job directory")
    return target


def model_name(value, assembly=False):
    ext = "SLDASM" if assembly else "SLDPRT"
    require(type(value) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,78}\."+ext, value,
                                               flags=re.ASCII | re.IGNORECASE)
            and ".." not in value and not PureWindowsPath(value).is_reserved(),
            f"expected a flat ASCII .{ext} file name")
    return value
