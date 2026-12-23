"""Synchronized ideal displacements for fixed shafts and straight guides."""

import csv
from hashlib import sha256
from math import atan2, degrees, fsum, hypot, isclose, isfinite, tau

from .mate_diagnose import _Frame, _System, _constraints, mate_diagnose
from .mates import (DIRECTION, LENGTH, _cross, _delta, _dot, _encode, _read_local,
                    _result, _source, _validate, _world)
from .radial_cam import pitch_at
from .validation import identifier, local, new_output, require

COMMANDS = {
    "mate-train-cycle": "sw mate-train-cycle REQUEST --intent FILE --mate ID [--reverse] [--samples N] [--out DIR] : synchronized radial train positions"
}


def _basis(spec, bodies, intent, contacts):
    """Remove all cam rows, then drive the shaft and each guide independently."""
    frame = _Frame(bodies, spec)
    system = _System(6*len(frame.cols))
    for step in spec["mates"]:
        if step["kind"] == "cam_follower":
            continue
        rows, _ = _constraints(step, bodies, frame)
        for row in rows:
            system.add(row, step["id"])
    motions = {m["instance"]:m for m in intent["inputs"]+intent["followers"]}
    controls = [intent["inputs"][0]] + [motions[s["b"]["instance"]] for s in contacts]
    for j, m in enumerate(controls):
        name = m["instance"]
        require(m["kind"] == ("translation" if j else "rotation"),
                "one rotary input and translating rollers required")
        row = frame.row(name, None, m["axis"], frame.origins[name] if j else None)
        require(system.add(row, name, j)[0], "dependent guide or drive at " + name)
    require(system.rank == system.n, "uncontrolled support motion")
    basis = [system.solve(drive=j) for j in range(len(controls))]
    gains = {}
    for name, m in motions.items():
        axis = m["axis"]
        rotate = m["kind"] == "rotation"
        point = m.get("point_mm", frame.origins[name])
        gains[name] = []
        for vec in basis:
            v, w = frame.read(vec, name, point)
            speed, blocked = (w, v) if rotate else (v, w)
            require(hypot(*blocked) <= 1e-7 and hypot(*_cross(speed, axis)) <= 1e-7,
                    "expected a fixed shaft or a straight guide at " + name)
            gains[name].append(_dot(speed, axis))

    # Fixed scalar coefficients are valid only while each rotating reference
    # stays invariant under its own shaft motion. Reject moving-axis linkages.
    for step in spec["mates"]:
        for side in ("a", "b"):
            ref = step[side]
            name = ref["instance"]
            m = motions.get(name)
            if m is None or m["kind"] != "rotation":
                continue
            point, axis = _world(ref, bodies[name])
            require(hypot(*_cross(axis, m["axis"])) <= DIRECTION and
                    (ref["surface"] == "plane" or
                     hypot(*_cross(_delta(point, m["point_mm"]), m["axis"])) <= LENGTH),
                    "moving reference outside fixed-shaft scope at " + step["id"])
    # Compare relative twist at a common point. The coefficients are
    # constant for fixed axes and pure translations, even across dwells.
    pairs = []
    for a,b in intent["rigid_pairs"]:
        point = frame.origins[a]
        columns = []
        for vec in basis:
            va,wa = frame.read(vec, a, point)
            vb,wb = frame.read(vec, b, point)
            columns.append(_delta(va+wa, vb+wb))
        for component in zip(*columns, strict=True):
            if any(abs(x)>1e-10 for x in component):
                pairs.append((a, b, component))
    return frame, motions, gains, pairs


def _profiles(spec, bodies, contacts, frame, motions, gains):
    plates = {p["file"]:p.get("plate") for p in spec["parts"]}
    for step in contacts:
        cam, roller = (step[k]["instance"] for k in ("a", "b"))
        drive = motions[cam]
        require(drive["kind"] == "rotation" and abs(gains[cam][0]) > 1e-10 and
                all(abs(x) < 1e-9 for x in gains[cam][1:]), "cam must be shaft-driven at " + step["id"])
        c, n, q, _, _ = frame.cams[step["id"]]
        delta = _delta(q, c)
        body = bodies[cam]
        basis = body["rotation"]
        u, v = _dot(delta, basis[:3]), _dot(delta, basis[3:6])
        offset = hypot(u, v)
        projection = _dot(delta, motions[roller]["axis"])
        require(abs(abs(projection)-offset) <= LENGTH, "roller guide must point radially")
        yield (step["id"], plates[body["file"]]["pitch_mm"], atan2(u, v), offset,
               1 if projection > 0 else -1, gains[cam][0]*(1 if _dot(n, drive["axis"]) > 0 else -1))


def _stops(spec, bodies, motions):
    for step in spec["mates"]:
        if step["kind"] != "limit_distance":
            continue
        a, b = step["a"], step["b"]
        p, n = _world(a, bodies[a["instance"]])
        q, _ = _world(b, bodies[b["instance"]])
        terms = []
        for ref, scale in ((a, 1), (b, -1)):
            name = ref["instance"]
            m = motions.get(name)
            if m and m["kind"] == "translation":
                terms.append((name, scale*_dot(n, m["axis"])))
        yield step, _dot(_delta(p, q), n), terms


def mate_train_cycle(request, intent, mate, *, samples=360, reverse=False):
    """Sample one reference cam revolution in the specified input direction."""
    identifier(mate)
    require(type(samples) is int and 12 <= samples <= 4096, "expected 12..4096 intervals")
    require(type(reverse) is bool, "expected boolean reverse")
    bodies, _ = _validate(request)
    report = mate_diagnose(request, intent)
    require(report["status"] == "OK", "diagnose and resolve the initial motion intent first")
    require(len(intent["inputs"]) == 1 and all(m["kind"] != "twist" for m in intent["followers"]),
            "one independent input, fixed shafts and translating guides required")
    cams = [s for s in request["mates"] if s["kind"] == "cam_follower"]
    require(all(s["a"]["surface"] == "cam_path" for s in cams), "radial cams only")
    require(any(s["id"] == mate for s in cams), "select a radial cam_follower mate")
    frame, motions, gains, pairs = _basis(request, bodies, intent, cams)
    tracks = list(_profiles(request, bodies, cams, frame, motions, gains))
    stops = list(_stops(request, bodies, motions))
    ref = next(c for c in tracks if c[0] == mate)
    sweep = (-tau if reverse else tau)/abs(ref[-1])
    columns = {name:name+("_deg" if m["kind"] == "rotation" else "_mm") for name,m in motions.items()}
    # Preserve signed, unwrapped turns. Separately verify the initial response
    # from the independent stroke basis, including downstream rack stages.
    def combine(weights, values):
        out = fsum(x*y for x,y in zip(weights, values, strict=True))
        require(isfinite(out), "nonfinite train displacement")
        return out

    slopes = [1.] + [side*rate*pitch_at(pitch, phase)[1]
                     for _,pitch,phase,_,side,rate in tracks]
    for row in report["responses"]:
        name = row["instance"]
        require(isclose(combine(gains[name], slopes), row["gains"][0], rel_tol=1e-6, abs_tol=1e-7),
                "nominal and instantaneous responses disagree at " + name)
    curve = []
    for i in range(samples+1):
        angle = sweep*i/samples
        controls = [angle]
        for key,pitch,phase,start,side,rate in tracks:
            r0 = pitch_at(pitch, phase)[0]
            require(abs(r0-start) <= LENGTH, "initial contact mismatch at " + key)
            controls.append(side*(pitch_at(pitch, phase+rate*angle)[0]-r0))
        for a,b,component in pairs:
            require(abs(combine(component, controls)) <= 1e-7,
                    f"rigid pair {a}/{b} separates at sample {i} of {samples}")
        pose = {name:combine(weights, controls) for name,weights in gains.items()}
        for step, initial, terms in stops:
            gap = initial + sum(pose[name]*scale for name,scale in terms)
            value = gap if initial > 0 else -gap
            require(step["min_mm"]-LENGTH <= value <= step["max_mm"]+LENGTH,
                    f"travel limit {step['id']} exceeded at sample {i} of {samples}")
        curve.append({columns[k]:degrees(x) if motions[k]["kind"] == "rotation" else x
                      for k,x in pose.items()})
    return _result("mate-train-cycle", "OK", mate=mate, input=intent["inputs"][0]["instance"],
                   input_turns=sweep/tau, intervals=samples, reverse=reverse, columns=columns,
                   request_sha256=sha256(_encode(request)).hexdigest(),
                   intent_sha256=sha256(_encode(intent)).hexdigest(), curve=curve,
                   contact_mates=[s["id"] for s in cams], sampled_limits=[s["id"] for s,_,_ in stops],
                   scope="ideal signed changes from assembly pose, sampled over one reference cam turn",
                   full_assembly_travel_verified=False, interference_verified=False,
                   actual_profile_verified=False, cad_started=False)


def register(sub):
    p = sub.add_parser("mate-train-cycle", allow_abbrev=False, help=COMMANDS["mate-train-cycle"])
    p.add_argument("source")
    p.add_argument("--mate", required=True, help="reference radial cam_follower ID")
    p.add_argument("--intent", required=True)
    p.add_argument("--samples", type=int, default=360)
    p.add_argument("--reverse", action="store_true", help="reverse the input shaft")
    p.add_argument("--out", help="new directory for train.csv")


def dispatch(args):
    path = local(args.source)
    spec = _read_local(path)
    result = mate_train_cycle(spec, _read_local(args.intent), args.mate,
                              samples=args.samples, reverse=args.reverse)
    if args.out is not None:
        dest = new_output(args.out)
        if "source_dir" in spec:
            require(not dest.is_relative_to(_source(spec,path.parent)), "write outside the model source directory")
        dest.mkdir(parents=True, exist_ok=False)
        with (dest/"train.csv").open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(result["curve"][0]))
            writer.writeheader()
            writer.writerows(result["curve"])
        result["artifact"] = str(dest/"train.csv")
    return result

