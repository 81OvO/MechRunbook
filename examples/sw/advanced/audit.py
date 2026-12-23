"""Offline readback of a closed synthetic example and its native evidence."""
from hashlib import sha256
import json
import math
from pathlib import Path, PureWindowsPath


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def read(file):
    return json.loads(file.read_text(encoding="utf8"))


def geometry(data):
    volumes = {"Carrier": 92576 - 760 * math.pi, "Rail": 8640,
               "InputRotor": 2276 * math.pi, "OutputRotor": 8420 * math.pi}
    for part, volume in volumes.items():
        d = data[part + ".SLDPRT"]
        require(d["phase"] == "reopened" and abs(d["volume_mm3"] - volume) < 0.01, "part volume mismatch")
    drawing = data["Carrier.SLDDRW"]
    views = drawing["views"]
    require(drawing["phase"] == "reopened" and drawing["first_angle"] is True and
            len(views) == 4 and len({v["orientation"] for v in views}) == 4 and
            all(PureWindowsPath(v["model"]).name == "Carrier.SLDPRT" for v in views), "wrong drawing or views")
    require(len(data["Carrier.SLDPRT"]["features"]) == 3 and data["Carrier.SLDPRT"]["faces"] == 22,
            "carrier topology changed")
    for i, view in enumerate(views):
        a = view["box"]
        require(0 < a[0] < a[2] < .42 and 0 < a[1] < a[3] < .297, "outside drawing area")
        for other in views[:i]:
            b = other["box"]
            require(a[0] > b[2] or b[0] > a[2] or a[1] > b[3] or b[1] > a[3], "overlapping views")


def assembly(data, name, expected, mates):
    a = data[name]
    require(a["phase"] == "reopened" and a["file"] == name, "wrong assembly or phase")
    components = {c["instance"]: c for c in a["tree"]}
    require(len(components) == len(a["tree"]) == len(expected) and
            sorted(PureWindowsPath(c["file"]).name for c in components.values()) == sorted(expected), "instance mismatch")
    require(sorted(m["type"] for m in a["mates"]) == sorted(mates), "wrong mate types")
    for m in a["mates"]:
        require(len(set(m["refs"])) == 2 and set(m["refs"]) <= components.keys(), "unknown mate owner")
    for c in components.values():
        parent = c["parent"]
        nested = name == "Transmission.SLDASM" and PureWindowsPath(c["file"]).name in ("Rail.SLDPRT", "Carrier.SLDPRT")
        require(c["suppression"] in (2, 3) and
                ((parent in components and PureWindowsPath(components[parent]["file"]).name == "Frame.SLDASM")
                 if nested else parent is None), "wrong parent or suppressed component")


def audit(root):
    lab = root / "lab"
    results = read(lab / "results.json")
    worker = read(lab / "worker.json")
    supervisor = read(lab / "supervisor.json")
    after = read(root / "after.json")
    require(worker["sw_pid"] == supervisor["sw_pid"] == after["pid"] and
            worker["sw_exit_utc"] == supervisor["sw_exit_utc"] and
            worker["sw_exit_code"] == supervisor["sw_exit_code"] == 0 and
            supervisor["job_empty"] is True and supervisor["native_component_passed"] is True and
            worker["documents_closed"] is True and worker["save_reopen_verified"] is True,
            "ownership, shutdown or reopen failed")
    require(all(after["checks"].get(k) is True for k in
                ("no_cad", "no_incident", "same_settings", "unregistered", "unchanged", "no_session"))
            and not after["logs"]["hits"] and not after["logs"]["cad_pids"], "postflight failed")
    require(results["sha256"] == {p.name: digest(p) for p in (lab / "models").iterdir()}, "changed output")
    require((lab / "models/Carrier.pdf").read_bytes()[:5] == b"%PDF-", "missing PDF")
    geometry(results)
    assembly(results, "Frame.SLDASM", ["Carrier.SLDPRT", "Rail.SLDPRT"], [16])
    assembly(results, "Transmission.SLDASM", ["Frame.SLDASM", "Carrier.SLDPRT", "Rail.SLDPRT",
                                           "InputRotor.SLDPRT", "OutputRotor.SLDPRT"], [0, 0, 1, 1, 10])

    assembly(results, "ScrewSlide.SLDASM", ["Carrier.SLDPRT", "InputRotor.SLDPRT"], [17])
    require(len(results["sha256"]) == 9 and results["manual_drag_verified"] is False and
            results["engineering_release"] is False, "wrong proof scope")
    gear, screw = results["gear_definition"], results["screw_definition"]
    require(gear["Reverse"] is False and sorted([gear["num"], gear["den"]]) == [.032, .064],
            "bad gear definition")
    require(screw["Reverse"] is False and screw["RevolutionType"] == 1 and
            abs(screw["RevolutionVal"] - .001) < 1e-9, "bad lead definition")
    events = [json.loads(line) for line in (lab / "events.jsonl").read_text(encoding="utf8").splitlines()]
    require(not any(e["stage"] in ("failure", "first_failure", "cleanup_failure") for e in events), "failed stage")
    for name in ("Transmission.SLDASM", "ScrewSlide.SLDASM"):
        rows = results[name + "_motion"]
        initial = results[name]
        end = results[name + "_after_drag"]
        require(initial["mates"] == end["mates"] and end["phase"] == "after_drag", "mate changes")
        hits = [e["details"] for e in events if e["stage"] == "hit" and e["details"]["file"] == name]
        driver = next(c["instance"] for c in initial["tree"] if PureWindowsPath(c["file"]).name == "InputRotor.SLDPRT")
        require(len(hits) == 2 and all(h["ok"] is True and h["input"] == h["name"] == driver for h in hits),
                "viewport did not hit the driver")
        require(rows == [e["details"] for e in events if e["stage"] == "viewport_sample" and
                         e["details"]["file"] == name], "sample trace differs")
        motion(rows, name)
        for a, b in zip(initial["tree"], end["tree"], strict=True):
            require(a["instance"] == b["instance"], "changed instance")
            if PureWindowsPath(a["file"]).name in ("Frame.SLDASM", "Rail.SLDPRT", "Carrier.SLDPRT"):
                require(all(abs(x - y) < 1e-7 for x, y in zip(a["pose"], b["pose"], strict=True)),
                        "support drift")
    return dict(offline_readback=True, engineering_release=False, manual_drag_verified=False)


def motion(rows, name):
    """Recompute both degrees and millimetres from raw SW transforms."""
    drive = name == "Transmission.SLDASM"
    expected = [(0, "initial")] + [(k, step) for k in (1, 2) for step in
                                   ("held_5", "held_10", "held_15", "held_20", "released", "rebuilt")]
    require([(r["segment"], r["step"]) for r in rows] == expected, "wrong motion sequence")

    def angle(pose, x):
        require(len(pose) == 16 and all(math.isfinite(v) for v in pose) and
                abs(pose[9] - x) < 1e-7 and abs(pose[10]) < 1e-7 and
                max(abs(pose[k]) for k in (2, 5, 6, 7)) < 1e-6 and
                max(abs(pose[k] - 1) for k in (8, 12)) < 1e-7 and
                abs(pose[0] - pose[4]) < 1e-7 and abs(pose[1] + pose[3]) < 1e-7 and
                abs(math.hypot(pose[0], pose[1]) - 1) < 1e-7, "non-rigid transform or axis drift")
        return math.degrees(math.atan2(pose[1], pose[0]))

    first = rows[0]
    zero = angle(first["input_pose"], -.024)
    if drive:
        follower_zero = angle(first["output_pose"], .024)
    require(abs(first["input_pose"][11] - (.012 if drive else .016)) < 1e-7, "bad input start")
    for i, r in enumerate(rows):
        p, q = r["input_pose"], r["output_pose"]
        theta = angle(p, -.024) - zero
        if drive:
            measured = angle(q, .024) - follower_zero
            require(abs(p[11] - .012) < 1e-7 and abs(q[11] - .012) < 1e-7, "gear seat drift")
            predicted = -theta / 2
        else:
            require(q is None, "screw follower should be stationary")
            measured = (p[11] - first["input_pose"][11]) * 1000
            predicted = theta / 360
        require(r["file"] == name and abs(theta - r["theta"]) < 1e-7 and
                abs(measured - r["response"]) < 1e-7 and abs(measured - predicted) < (.01 if drive else .0001),
                "wrong signed travel")
        if r["step"].startswith("held"):
            direction = 1 if r["segment"] == 1 else -1
            require((theta - rows[i - 1]["theta"]) * direction > .2, "driver stalled or reversed")
        if r["step"] == "rebuilt":
            require(abs(theta - rows[i - 1]["theta"]) < .01, "release pose lost")
    require(rows[6]["theta"] > 20 and rows[6]["theta"] - rows[-1]["theta"] > 20 and
            abs(rows[-1]["theta"]) < 5, "insufficient travel")


if __name__ == "__main__":
    import sys
    print(json.dumps(audit(Path(sys.argv[1]))))

