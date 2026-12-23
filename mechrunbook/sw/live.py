"""One reviewed request to a dedicated, already-running local add-in or test fixture."""

import base64
import ctypes
import hashlib
import json
import os
import re
import secrets
import subprocess
import sys
import time


def _worker():
    # This child makes only synchronous local pipe calls. The parent enforces a
    # hard deadline even if a pipe stalls. No shell, COM, retry or CAD teardown.
    import msvcrt
    from ctypes import wintypes
    import struct

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    def api(name, result, *args):
        fn = getattr(kernel, name)
        fn.argtypes, fn.restype = args, result
        return fn

    handle, dword = wintypes.HANDLE, wintypes.DWORD
    open_pipe = api("CreateFileW", handle, wintypes.LPCWSTR, dword, dword, handle, dword, dword, handle)
    server = api("GetNamedPipeServerProcessId", wintypes.BOOL, handle, ctypes.POINTER(dword))
    query = api("OpenProcess", handle, dword, wintypes.BOOL, dword)
    clocks = api("GetProcessTimes", wintypes.BOOL, handle, *[ctypes.POINTER(ctypes.c_uint64)]*4)
    close = api("CloseHandle", wintypes.BOOL, handle)
    raw = sys.stdin.buffer.read(2*1024*1024 + 1)
    envelope = json.loads(raw)
    desc = envelope["session"]
    if not re.fullmatch(r"MechLive_[a-f0-9]{32}", desc["pipe"]):
        raise ValueError("bad pipe")
    # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION, never allow impersonation.
    pipe = open_pipe("\\\\.\\pipe\\" + desc["pipe"], 0xc0000000, 0, None, 3, 0x110000, None)
    if pipe in (None, handle(-1).value):
        raise OSError("session unavailable or busy")
    with os.fdopen(msvcrt.open_osfhandle(pipe, os.O_RDWR | os.O_BINARY), "r+b", 0) as stream:
        pid = dword()
        if not server(pipe, ctypes.byref(pid)) or pid.value != desc["pid"]:
            raise OSError("pipe owner mismatch")
        proc = query(0x1000, False, pid)
        if not proc:
            raise OSError("server identity unavailable")
        try:
            stamps = [ctypes.c_uint64() for _ in range(4)]
            if (not clocks(proc, *[ctypes.byref(v) for v in stamps]) or
                    stamps[0].value + 504911232000000000 != desc["started_utc_ticks"]):
                raise OSError("stale session")
        finally:
            close(proc)

        def read(count):
            data = bytearray()
            while len(data) < count:
                piece = stream.read(min(count - len(data), 65536))
                if not piece:
                    raise EOFError("short response")
                data.extend(piece)
            return data

        packet = struct.pack("<I", len(raw)) + raw
        if stream.write(packet) != len(packet):
            raise OSError("incomplete write")
        size, = struct.unpack("<I", read(4))
        if not 0 < size <= 32 * 1024 * 1024:
            raise ValueError("bad response length")
        response = read(size)
        stream.write(struct.pack("<IB", 1, 1))
        sys.stdout.buffer.write(response)


if __name__ == "__main__":  # Invoked with -I -S in a disposable Python process.
    try:
        _worker()
    except Exception as exc:
        # Never include the request/session or file contents in diagnostics.
        sys.exit("pipe worker failed: " + type(exc).__name__)
    sys.exit(0)


from .. import __version__
from ..artifacts import _read, decode
from .validation import fields, local, require

COMMANDS = {"live": "sw live REQUEST --session SESSION_JSON [--timeout-ms MS] "
                   "[--controlled-local --sha256 DIGEST] [--external MechLiveExternal.exe]"}
FIXTURE = ("echo", "fail", "delay", "stats", "reenter")
PRODUCTION = ("query", "select", "inspect", "batch", "edit")


def _session(path):
    desc = decode(_read(path, 4096))
    fields(desc, "protocol", "pid", "started_utc_ticks", "pipe", "token", "mode")
    require(type(desc["protocol"]) is int and desc["protocol"] == 1 and
            type(desc["pid"]) is int and 0 < desc["pid"] < 2**31 and
            type(desc["started_utc_ticks"]) is int and 0 < desc["started_utc_ticks"] < 2**63 and
            desc["mode"] in ("addin", "fixture") and
            type(desc["pipe"]) is str and re.fullmatch("MechLive_[0-9a-f]{32}", desc["pipe"]) and
            type(desc["token"]) is str and re.fullmatch("[0-9a-f]{64}", desc["token"]),
            "invalid session descriptor")
    return desc


def live(request, session, *, timeout_ms=30000, controlled_local=False, sha256=None, external=None):
    """Validate the original bytes once. Never infer approval from the request."""
    require(type(timeout_ms) is int and 100 <= timeout_ms <= 600000, "timeout_ms must be 100..600000")
    raw = _read(local(request), 1048576)
    document = decode(raw)
    fields(document, "op", "body")
    require(type(document["body"]) is dict, "body must be an object")
    path = local(session)
    desc = _session(path)
    fixture = desc["mode"] == "fixture"
    digest = hashlib.sha256(raw).hexdigest()
    op = document["op"]
    require(op in (FIXTURE if fixture else PRODUCTION), "unsupported operation for this session")
    if fixture:
        require(external is None and controlled_local is False and sha256 is None,
                "fixture cannot run an approved CAD request")
    else:
        require(controlled_local is True and digest == sha256, "explicit approval and raw request digest required")
    command = [sys.executable, "-I", "-S", os.path.abspath(__file__)]
    mode = desc["mode"]
    if external is not None:
        exe = local(external)
        require(op in ("inspect", "batch", "edit") and exe.name == "MechLiveExternal.exe" and exe.is_file(),
                "expected the trusted comparison executable and a copy operation")
        mode = "external"
        command = [str(exe)]
    require(os.name == "nt", "the local add-in transport requires Windows")
    request_id = secrets.token_hex(16)
    tick = ctypes.WinDLL("kernel32.dll", winmode=0x800).GetTickCount64
    tick.restype = ctypes.c_ulonglong
    start = time.perf_counter()
    deadline = tick() + timeout_ms
    packet = dict(session=desc, id=request_id, deadline=deadline, mode=mode, approval=sha256,
                  data=base64.b64encode(raw).decode("ascii"))
    report = dict(schema=1, version=__version__, tool="sw live", operation="live", mode=mode,
                  request_id=request_id, request_sha256=digest, op=op, session_pid=desc["pid"],
                  session_started_utc_ticks=desc["started_utc_ticks"], status="ERROR",
                  native_status="NOT_RUN" if fixture else "UNVERIFIED", cad_started=False)
    # Separate create-only local evidence survives a controller crash. Never log
    # the bearer token, geometry or source names. Session directories are private.
    audit = path.parent / ("controller-" + request_id + ".jsonl")
    with audit.open("x", encoding="utf-8") as log:
        def record(event):
            item = {k: v for k, v in report.items() if k not in ("result", "error")}
            log.write(json.dumps(dict(item, event=event, utc_ns=time.time_ns())) + "\n")
            log.flush()
        record("dispatch")
        try:
            child = subprocess.run(command, input=json.dumps(packet).encode("ascii"), capture_output=True,
                                   timeout=max(0, (deadline-tick())/1000),
                                   creationflags=subprocess.CREATE_NO_WINDOW)
            report["worker_exit_code"] = child.returncode
            if child.returncode != 0:
                marker = re.fullmatch(rb"(?:pipe worker failed: )?([A-Za-z]{1,48}(?:Error|Exception))",
                                      child.stderr.strip())
                if marker:
                    report["worker_error"] = marker.group(1).decode("ascii")
                raise RuntimeError("worker unavailable, busy, disconnected or identity mismatch")
            reply = decode(child.stdout)
            require(type(reply) is dict and reply.get("id") == request_id and reply.get("mode") == mode and
                    reply.get("sha256") == digest and type(reply.get("result")) is dict and
                    reply["result"].get("status") in ("OK", "ERROR", "FAIL", "UNVERIFIED"),
                    "invalid or unrelated response")
            result = reply["result"]
            report.update(result=result, status=result["status"], queue_ms=reply.get("queue_ms"))
            if tick() >= deadline:
                raise subprocess.TimeoutExpired(command, timeout_ms/1000)
        except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as exc:
            timeout = isinstance(exc, subprocess.TimeoutExpired) or tick() >= deadline
            report.update(status="ERROR", error="deadline exceeded" if timeout else str(exc),
                          fault="timeout" if timeout else "transport", outcome="unknown")
        report["elapsed_ms"] = (time.perf_counter()-start)*1000
        record("finished")
    return report


def register(sub):
    parser = sub.add_parser("live", allow_abbrev=False, help="Send one reviewed request to a dedicated local session")
    parser.add_argument("source", help="UTF-8 request file with op and body")
    parser.add_argument("--session", required=True, help="private session.json created by the add-in or offline fixture")
    parser.add_argument("--timeout-ms", type=int, default=30000)
    parser.add_argument("--controlled-local", action="store_true", help="approve a dedicated add-in lab session")
    parser.add_argument("--sha256", help="reviewed SHA-256 of the request file bytes")
    parser.add_argument("--external", help="explicit trusted path to MechLiveExternal.exe for an external COM comparison")


def dispatch(args):
    return live(args.source, args.session, timeout_ms=args.timeout_ms, controlled_local=args.controlled_local,
                sha256=args.sha256, external=args.external)
