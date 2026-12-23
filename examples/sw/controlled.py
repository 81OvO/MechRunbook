"""One approved local Windows operation with preflight and post-exit checks.

Dry preflight is the default. This wrapper never retries. Never use unattended.
"""
import argparse
import ctypes
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
# Also support runpy callers whose working directory is outside this checkout.
sys.path.insert(0, str(ROOT))
try:
    from mechrunbook.sw.environment import APP_HELP, application
finally:
    sys.path.pop(0)

PREFS = {"Units Type","Angle Units","Interval for AutoSave","EnableBackups","Backup Copies",
         "Backup to original path","Backup directory","Open Documents On Startup","DoNotSaveReadOnlyDocs",
         "Active Color Scheme Name","Maximize Documents On Open","Color Theme ID","Time Units"}


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(year):
    need(type(year) is int and 1000<=year<=9999, "missing settings year")
    import winreg
    result = {}
    for section in ("AddInsStartup","General","Colors","Feature Colors"):
        addins = section == "AddInsStartup"
        base = "Software\\SolidWorks\\" + ("" if addins else f"SOLIDWORKS {year}\\")
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,base+section) as key:
            children, entries, _ = winreg.QueryInfoKey(key)
            values = {}
            if addins:
                for i in range(children):
                    label = winreg.EnumKey(key, i)
                    with winreg.OpenKey(key, label) as child:
                        try:
                            values[label] = repr(winreg.QueryValueEx(child,""))
                        except FileNotFoundError:
                            values[label] = None
            else:
                for i in range(entries):
                    label, value, kind = winreg.EnumValue(key,i)
                    if section != "General" or label in PREFS:
                        values[label] = repr((value,kind))
        need(bool(values), "cannot read settings: "+section)
        result[section] = dict(count=len(values),sha256=digest(json.dumps(values,sort_keys=True).encode()))
    return result


def now():
    # Seven fractional digits for DateTimeOffset's round-trip format.
    return datetime.now(timezone.utc)


def query(start,pid=0,*,year):
    need(type(year) is int and 1000<=year<=9999, "missing observation year")
    ps = Path(os.environ["SystemRoot"])/"System32/WindowsPowerShell/v1.0/powershell.exe"
    stamp = start.strftime("%Y-%m-%dT%H:%M:%S.%f")+"0+00:00"
    proc = subprocess.run([ps,"-NoProfile","-NonInteractive","-File",HERE/"Observe.ps1","-Since",stamp,
                           "-OwnerPID",str(pid),"-ReleaseYear",str(year)], stdin=subprocess.DEVNULL,capture_output=True,timeout=40)
    need(proc.returncode==0 and not proc.stderr,"cannot verify event logs or process list")
    observed = json.loads(proc.stdout)
    need(type(observed.get("year")) is int and observed["year"]==year, "event monitor year mismatch")
    return observed


def save(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value,f,ensure_ascii=False,indent=2)
        f.write("\n")


def cli(*args):
    child = subprocess.run([sys.executable,"-B","-S","-X","utf8","-m","mechrunbook","sw",*args],
                           cwd=ROOT,stdin=subprocess.DEVNULL,capture_output=True,timeout=420)
    need(not child.stderr,"unexpected CLI diagnostics")
    return child.returncode,json.loads(child.stdout)


def main(a):
    need(os.name=="nt","Windows only")
    kernel = ctypes.WinDLL("kernel32.dll",use_last_error=True)
    mutex = kernel.CreateMutexW
    mutex.argtypes = [ctypes.c_void_p,ctypes.c_int,ctypes.c_wchar_p]
    mutex.restype = ctypes.c_void_p
    handles = []
    try:
        for key in (r"Local\MechRunbook_CAD_Control",):
            ctypes.set_last_error(0)
            h = mutex(None,0,key)
            need(h and ctypes.get_last_error()!=183, "other capture in progress")
            handles.append(h)
        return controlled(a)
    finally:
        for h in handles:
            kernel.CloseHandle(ctypes.c_void_p(h))


def controlled(a):
    job = a.job.absolute()
    validated, v = cli("validate",job,"--validator",a.validator.absolute())
    need(validated==0 and v["job_sha256"]==a.sha256 and v["status"]=="VALIDATED","job review required")
    app_info = application(a.app)
    year = app_info["year"]
    hashes = {}
    for name in ("app","lab","validator","template"):
        file = getattr(a,name)
        if file is not None:
            hashes[name] = digest(file.read_bytes())
    baseline = snapshot(year)
    start = now()-timedelta(seconds=2)
    first = query(start,year=year)
    need(first["cad_pids"]==[] and first["hits"]==[], "existing SW session or recent fault")
    info = dict(schema=1,job_sha256=a.sha256,job_operation=v["job_operation"],hashes=hashes,
                settings_before=baseline,preflight=first,application=app_info,engineering_release=False)
    if not a.approved_local:
        return 0,dict(info,status="PREFLIGHT_ONLY",cad_started=False)
    need(a.out is not None,"fresh session directory required")
    dest = a.out.absolute()
    need(dest.parent.is_dir() and not dest.exists() and not dest.resolve().is_relative_to(job.parent.resolve()),
         "choose a fresh external session directory under an existing trusted parent")
    dest.mkdir()
    save(dest/"before.json", info)
    results = dest/"lab"
    options = ["execute",job,"--lab",a.lab.absolute(),"--controlled-local","--sha256",a.sha256,
               "--app",a.app.absolute(),"--out",results]
    if a.template is not None:
        options.extend(["--template",a.template.absolute()])
    code,run = 2,{"status":"ERROR"}
    try:
        code,run = cli(*options)
        save(dest/"execute.json",run)
    finally:
        finish = now()
        time.sleep(17)
        worker = results/"worker.json"
        owner = 0
        for path in (worker,results/"worker-error.json"):
            try:
                data = json.loads(path.read_bytes())
            except (OSError,ValueError):
                continue
            if type(data) is dict and type(data.get("sw_pid")) is int and data["sw_pid"]>0:
                owner = data["sw_pid"]
                break
        observed = query(start,owner,year=year)
        after = snapshot(year)
        try:
            observed_app = application(a.app)
        except (OSError, ValueError):
            observed_app = None  # Keep the observation, never certify an unidentified executable.
        watching = (datetime.fromisoformat(observed["through"])-finish).total_seconds()
        clean = not observed["hits"] and not observed["cad_pids"] and watching>=16
        event = dict(schema=1,host_exit=code,host_returned=finish.isoformat(),extra_seconds=watching,
                     sw_pid=owner,logs=observed,application=observed_app,settings_after=after,
                     selected_unchanged=baseline==after if app_info==observed_app else None,
                     events_clean=clean if app_info==observed_app else None,engineering_release=False)
        save(dest/"after.json",event)
    if app_info!=observed_app or not clean or baseline!=after or code not in (1,3) or owner<=0:
        if results.is_dir():
            _,report = cli("audit",job,"--results",results)
            save(dest/"audit.json",report)
        raise ValueError("native run or follow-up failed, stop and inspect before.json, after.json and lab receipts")
    record = json.loads(worker.read_bytes())
    need(datetime.fromisoformat(first["through"]) <= datetime.fromisoformat(record["sw_start"]) <
         datetime.fromisoformat(record["sw_exit"]) <= finish, "time window does not enclose process")
    rc, report = cli("audit",job,"--results",results)
    save(dest/"audit.json",report)
    need(rc==code and report["evidence_consistent"] is True,"inconsistent evidence, stop")
    note = dict(schema=1,job_sha256=a.sha256,evidence_sha256=report["evidence_sha256"],
                reviewer="local event and selected setting monitor",events="CLEAN",settings="UNCHANGED")
    save(dest/"monitor.json",note)
    rc,final = cli("audit",job,"--results",results,"--review",dest/"monitor.json")
    save(dest/"review.json",final)
    need(rc==code and final["evidence_consistent"] is True,"final evidence mismatch")
    return rc,final


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("job","validator","lab","app","template","out"):
        p.add_argument("--"+name,type=Path,required=name not in ("template","out"),help=APP_HELP if name=="app" else None)
    p.add_argument("--sha256",required=True)
    p.add_argument("--approved-local",action="store_true",help="authorized single local CAD operation")
    try:
        rc,answer = main(p.parse_args())
    except Exception as e:
        rc,answer = 2,dict(status="ERROR",error=str(e),engineering_release=False)
    print(json.dumps(answer,ensure_ascii=True))
    sys.exit(rc)
