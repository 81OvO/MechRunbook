"""Local Windows Adams Solver 2024.1.1. All launcher arguments are internal."""
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess

from ..sw.validation import local, require

LAUNCHER = "fa6e13956e007c08800de571962bcf85cef928da9896667a8a1b9adba7ae103a"
VERSION = "Adams Modeler 2024.1.1"


def installation():
    # Only fixed local disks at the conventional vendor path. Never search PATH
    # or run a launcher named in a case. The installation itself must be trusted.
    if os.name == "nt":
        import ctypes
        drive_type = ctypes.WinDLL("kernel32.dll", winmode=0x800).GetDriveTypeW
        drive_type.argtypes = [ctypes.c_wchar_p]
        drive_type.restype = ctypes.c_uint
        for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ":
            drive = letter + ":\\"
            if drive_type(drive) != 3:
                continue
            folder = Path(drive) / "Program Files/MSC.Software/Adams Modeler/2024_1_1"
            launcher = local(folder / "common/mdi.bat")
            if launcher.is_file() and sha256(launcher.read_bytes()).hexdigest() == LAUNCHER:
                return folder
    return None


def validate_folder(folder, install):
    require(re.fullmatch(r"[A-Za-z]:[\\a-zA-Z0-9._-]+", str(folder)),
            "run requires a fixed local ASCII output path without spaces")
    require(not folder.is_relative_to(install) and not install.is_relative_to(folder),
            "solver and job paths may not overlap")


def execute(folder, install):
    """Use a short-lived NTFS junction for this release's unquoted batch paths."""
    import _winapi

    validate_folder(folder, install)
    cmd = Path(os.environ["SystemRoot"]) / "System32/cmd.exe"
    require(cmd.is_file(), "Windows command interpreter not found")
    temp = folder / "tmp"
    temp.mkdir()
    env = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "PYTHON_EXE", "MDI_PRODUCT_NAME"):
        env.pop(name, None)
    env.update(TEMP=str(temp), TMP=str(temp))
    link = folder / "runtime"
    _winapi.CreateJunction(str(install), str(link))
    try:
        require(link.resolve(strict=True) == install, "unexpected solver path")
        exe = link / "common/mdi.bat"
        args = f'"{cmd}" /d /v:off /s /c ""{exe}" ru-standard model.acf"'
        with (folder / "console.log").open("xb") as log:
            result = subprocess.run(args, executable=str(cmd), cwd=folder, env=env,
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW, timeout=180)
        require(result.returncode == 0, f"Adams launcher exited {result.returncode}, see console.log")
        return result.returncode
    finally:
        if (link.parent == folder and link.lstat().st_reparse_tag == 0xA0000003
                and link.resolve(strict=True) == install):
            os.rmdir(link)
