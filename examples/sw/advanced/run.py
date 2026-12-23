"""One controlled run of the synthetic SOLIDWORKS example. Never retries."""
import argparse
import ctypes
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import time

HERE = Path(__file__).resolve().parent
monitor = runpy.run_path(str(HERE.parent / "controlled.py"))
save, need = monitor["save"], monitor["need"]


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def digest(p):
    with p.open("rb") as f:
        sha = hashlib.sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            sha.update(block)
        return sha.hexdigest()


def registered(year):
    import winreg as w
    guid = "{0C9E68E3-D45F-43F3-881E-17B2273D87B7}"
    paths = [r"Classes\MechRunbook.Live", "Classes\\CLSID\\" + guid,
             "SolidWorks\\Addins\\" + guid, "SolidWorks\\AddInsStartup\\" + guid,
             f"SolidWorks\\SOLIDWORKS {year}\\Addins\\" + guid]
    for key in paths:
        for hive in (w.HKEY_CURRENT_USER, w.HKEY_LOCAL_MACHINE):
            for view in (w.KEY_WOW64_32KEY, w.KEY_WOW64_64KEY):
                try:
                    with w.OpenKey(hive, "Software\\" + key, 0, w.KEY_READ | view):
                        return True
                except FileNotFoundError:
                    pass
    return False


def run(a):
    tool = a.tool.resolve(strict=True)
    out = a.out.absolute()
    need(tool.name.lower() == "examplelab.exe" and not out.exists(), "fresh output and local example build required")
    if not a.controlled_local:
        return subprocess.run([tool, "--dry-run", "--out", out], timeout=75).returncode
    need(os.name == "nt" and not ctypes.windll.shell32.IsUserAnAdmin(), "non-elevated Windows account required")
    need(not any(k.startswith("MECHRUNBOOK_LIVE") for k in os.environ), "unexpected live environment")
    params = ["app", "part", "assembly", "drawing"]
    paths = [getattr(a, key).resolve(strict=True) for key in params]
    meta = monitor["application"](paths[0])
    year = meta["year"]
    start = monitor["now"]() - timedelta(seconds=2)
    pre = monitor["query"](start, year=year)
    need(not pre["cad_pids"] and not pre["hits"] and not registered(year), "existing host, incident or add-in mapping")
    prefs = monitor["snapshot"](year)
    hashes = [digest(p) for p in [tool, *paths]]
    out.mkdir()
    save(out / "before.json", dict(application=meta, preferences=prefs, hashes=hashes, observed=pre, registered=False))
    lab = out / "lab"
    args = [tool, "--controlled-local", "--out", lab]
    for key, p in zip(params, paths):
        args.extend(["--" + key, p])
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                creationflags=subprocess.CREATE_NO_WINDOW, timeout=540)
        save(out / "execute.json", dict(code=result.returncode, stdout=result.stdout.decode("utf8", "replace"),
                                       stderr=result.stderr.decode("utf8", "replace")))
    finally:
        time.sleep(17)
        pid = read(lab / "owner.json")["pid"] if (lab / "owner.json").exists() else 0
        events = monitor["query"](start, pid, year=year)
        after = monitor["snapshot"](year)
        checks = dict(no_incident=not events["hits"], no_cad=not events["cad_pids"],
                      same_settings=prefs == after, unregistered=not registered(year),
                      unchanged=hashes == [digest(p) for p in [tool, *paths]],
                      no_session=not (lab / "session/session.json").exists())
        save(out / "after.json", dict(logs=events, checks=checks, preferences=after, pid=pid))
        print(checks)
    s = read(lab / "supervisor.json")
    w = read(lab / "worker.json")
    print("native", result.returncode, s.get("sw_exit_hex"), w.get("failed_stage"), w.get("error"))
    need(all(checks.values()) and result.returncode == 3 and s.get("native_component_passed") and
         s["job_empty"] and s["sw_exit_code"] == w["sw_exit_code"] == 0 and w["documents_closed"]
         and w["save_reopen_verified"] and s["template_sha256"] == w["template_sha256"] == hashes[2:],
         "inspect native, shutdown and incident evidence before any further operation")
    evidence = read(lab / "results.json")
    need(evidence["sha256"] == {p.name: digest(p) for p in (lab / "models").iterdir()}, "output changed")
    save(out / "checked.json", dict(native_examples_verified=True, engineering_release=False, manual_drag_verified=False,
                                    evidence_sha256=digest(lab / "results.json")))
    return 0


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--controlled-local", action="store_true")
    p.add_argument("--tool", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    for key in ("app", "part", "assembly", "drawing"):
        p.add_argument("--" + key, type=Path)
    args = p.parse_args()
    if args.controlled_local and not all((args.app, args.part, args.assembly, args.drawing)):
        p.error("supply a trusted executable and the three trusted blank templates")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateMutexW
    create.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    create.restype = ctypes.c_void_p
    ctypes.set_last_error(0)
    gate = create(None, 0, r"Local\MechRunbook_CAD_Control")
    need(gate and ctypes.get_last_error() != 183, "another capture is active")
    try:
        return run(args)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(gate))


if __name__ == "__main__":
    raise SystemExit(main())
