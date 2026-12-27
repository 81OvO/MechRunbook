"""Synthetic offline audit fixtures. No native document, host or release receipt."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path, PureWindowsPath
import runpy
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parents[1] / "examples/sw/bridge"
PLAN = runpy.run_path(str(HERE / "plan.py"))
P, B = PLAN["pkg"], PLAN["strict"]
D = json.loads((HERE / "bolted/bridge.json").read_bytes())
PLATE, FOOT, RAM, BOLT, GUIDE, RING, BED, TOP, DRY, SHEET, DRAW = (
    B[k] for k in ("PLATE", "FOOT", "RAM", "BOLT", "GUIDE", "RING", "BED", "PRESS", "DRY", "SHEET", "DRAWING"))
FILES = P["OUTPUT"] | {DRY, BOLT}
FOLDER = PureWindowsPath("C:/synthetic/lab")


def pose(x, y, z):
    return [1, 0, 0, 0, 1, 0, 0, 0, 1, x/1000, y/1000, z/1000, 1, 0, 0, 0]


def hex_digest(value):
    return sha256(value.encode()).hexdigest()


def sample_part(d, p, phase, folder, file):
    item = deepcopy(p["parts"][file])
    item.pop("quantity")
    item.pop("mass_kg")
    item["features"] = [dict(name=n, id=i+1, type="Extrusion" if not i else "ICE")
                        for i, n in enumerate(item["features"])]
    item.update(file=file, phase=phase, path=str(folder/file), revision=d["revision"], material="Steel",
                sketches=[dict(name=a["name"]+"_Profile", status=3, dangling=0, over_defined=0)
                          for a in item["features"]], density_kg_m3=7850, equations=[], dimension=None, depth_mm=None)
    if file == PLATE:
        item.update(dimension="D1@MR_Plate@Bridge.Part", depth_mm=p["gauge_mm"],
                    equations=[dict(index=i, status=i, expression=eq, value=p["gauge_mm"], **{"global": i == 0})
                               for i, eq in enumerate(('"MR_Gauge" = %smm' % p["gauge_mm"], '"D1@MR_Plate"="MR_Gauge"'))])
    return item


def sample_sheet(d, p, phase, folder, roles=None):
    product = roles is not None
    file, model = (DRAW, TOP) if product else (SHEET, PLATE)
    sheet = dict(phase=phase, file=file, path=str(folder/file), first_angle=True, unit=0, loaded=[str(folder/model)],
                 state="A" if phase == "initial" else "B", read_only=phase != "edited", views=[], rows=[], balloons=[],
                 notes=["仅供设计评审，禁止据此加工。", "系列    " + d["revision"]], dimensions=[])
    sheet["loaded"] = [str(folder/f) for f in
                       (list(B["QUANTITY"]) + [BED, TOP, DRAW] if product else [PLATE, SHEET])]
    h = (d["width_mm"]/2+8)*.001
    inner = h - (.0127 if product else .00635)
    cap = d["home_mm"] + d["ram_height_mm"] + d["cap_mm"]
    for name, orientation, x0, y, width, height in [
            ("front", 1, .081 if product else .146, .205 if product else .197, d["length_mm"], d["width_mm"]),
            ("side", 3, .207 if product else .285, .205 if product else .197,
             cap if product else p["gauge_mm"], d["width_mm"]),
            ("iso", 7, .081 if product else .322, .100 if product else .094, 200 if product else 120, 130),
            ("B", -1, .207 if product else .366, .123 if product else .197,
             cap if product else p["gauge_mm"], d["width_mm"]),
            ("C", -1, .1855, .056, cap, d["width_mm"])][:5 if product else 4]:
        x = (d["length_mm"]-d["foot_width_mm"])/2000 if name == "C" else 0
        cut = None if orientation > 0 else dict(label=name, auto_hatch=True, partial=False, hatches=3,
                                               line=[x,-h,0,x,-inner,0,x,h,0,x,inner,0])
        scale = .4 if orientation == 7 else .35 if name == "C" else .5 if product else 1
        dx, dy = .00594 + width*scale/2000, .00594 + height*scale/2000
        sheet["views"].append(dict(name=name, orientation=orientation, cut=cut, config="synthetic", type=2 if cut else 7,
                                   box=[x0-dx, y-dy, x0+dx, y+dy], scale=scale, visible=True, stale=False,
                                   reference=str(folder/model), model=str(folder/model)))
    dims = [(d["length_mm"], 2, 1), (p["gauge_mm"], 2, 1)]
    if not product:
        dims += [(d["width_mm"], 2, 1), (d["hole_mm"], 6, 1), (11, 6, 1), (6.6, 6, 1),
                 (d["length_mm"]-d["foot_width_mm"], 2, 2), (2*d["bolt_y_mm"], 2, 2)]
    for i, (value, kind, count) in enumerate(dims):
        sheet["dimensions"].append(dict(name="RD"+str(i), view="side" if i == 1 else "front", mm=value,
                                        attachments=count, overridden=False, dangling=False, dimension_type=kind,
                                        type=2 if i == 1 and not product else 0, lower_mm=-.05, upper_mm=.05,
                                        position=[.249, .127, 0]))
    if not product:
        sheet["notes"].extend(["A 面平面度 0.03 mm。", "4 × Ø6.6 贯通，正面沉孔 Ø11 深 6.5。", "两中心面对称"])
        left, half, t = -d["length_mm"]/2000, d["width_mm"]/2000, p["gauge_mm"]/1000

        def attached(z, x):
            return dict(position=[x,.205,0], dangling=False, attachments=1,
                        edges=[[left,half,z,left,-half,z]])

        sheet["dimensions"][1]["attachment"] = dict(position=[.249,.127,0], dangling=False, attachments=1,
                                                    edges=[[left,-half,t,left,-half,0]])
        sheet["dimensions"][-1]["position"] = [.146 + d["length_mm"]/2000 + .008, .197, 0]
        sheet.update(datums=[dict(label="A", attached=True, view="side", attachment=attached(0,.261))],
                     gtols=[dict(format=1, symbols=["<IGTOL-PARA>"], values=["0.04", "", "A", "", ""],
                                 view="side", attached=True, attachment=attached(t,.310))],
                     finishes=[dict(view="side", maximum="Ra 1.6", attached=True, attachment=attached(t,.314))])
        return sheet
    sheet["notes"].extend(["M6×25", "M6 深 16，底孔 Ø5 深 20", "额定行程 %s mm" % p["loaded_stroke_mm"]])
    for i, file in enumerate([FOOT, PLATE, BOLT, GUIDE, RING, RAM]):
        instances = [r["id"] for r in roles.values() if r["file"] == file]
        part, count, num = file.split(".")[0], len(instances), str(i+1)
        sheet["rows"].append(dict(number=num, part=part, count=count, paths=[str(folder/file)]*count,
                                  cells=[num, part, "Steel", str(count)], columns=[202, 201, 0, 203],
                                  instances=instances, property="MR_Stock"))
        z = d["home_mm"] + (d["ram_height_mm"] - d["sleeve_length_mm"])/2
        x = .207+(z-(d["home_mm"]+d["ram_height_mm"]+d["cap_mm"])/2)/2000
        instance = instances[0]
        if file == BOLT:
            instance = "Press-1/" + roles["RP"]["id"]
            pos = [.158, .031, 0]
            line = [.161,.034,0, .1855 + .00035*(p["bolt_seat_mm"]-cap/2), .056+.00035*d["bolt_y_mm"],0]
        elif file == RAM:
            instance = "Press-1/" + instance
            pos = [x, .087, 0]
            line = [x,.091,0,x,.123-.00015*d["ram_od_mm"],0]
        else:
            tx = .207 + .0005*({FOOT: d["foot_height_mm"]/2, PLATE: d["foot_height_mm"]+p["gauge_mm"]/2,
                                GUIDE: cap-d["cap_mm"]/2, RING: p["first_contact_mm"]-d["ring_height_mm"]/2}[file]-cap/2)
            pos = [tx,.24,0]
            line = [tx,.236,0,tx,.205,0]
        sheet["balloons"].append(dict(number=num, text=num, linked=True, dangling=False, attachments=1,
                                     target=str(folder/file), instance=instance, table="BOM",
                                     view="B" if file == RAM else "C" if file == BOLT else "side",
                                     position=pos, leaders=[line]))
    return sheet


def sample_motion(d, p, phase, sign, top, links):
    dry = phase.endswith("-empty")
    start = p["home_mm"]
    low = p["empty_lower_mm" if dry else "first_contact_mm"]
    n = (start-low)/12
    a, b = (start, low) if sign < 0 else (low, start)
    frames = []
    for i, step in enumerate(["initial"]+["held"]*15+["released", "rebuilt"]):
        command = a+sign*n*i if i <= 12 else b+sign*[.2, 1, 3, 3, 3][i-13]
        exact = max(low, min(start, command))
        delta = sign*n if 1 <= i <= 12 else command-b if 13 <= i <= 15 else 0
        frames.append(dict(phase=phase, sign=sign, step=step, command_mm=command, delta_mm=delta, pose=pose(0, 0, exact),
                           ground=pose(0, 0, 0), seat=None if dry else top["ring"]["pose"], cap=top["guide"]["pose"],
                           gap_mm=exact-low, upper_gap_mm=start-exact, reply=i <= 12 if step == "held" else None,
                           ram_fixed=False, bed_fixed=True, ram_id=top["ram"]["occurrence"], bed_id=top["root"]["occurrence"]))
    return dict(sign=sign, phase=phase, samples=frames, begun=True, ended=True, source="drag_api", links=deepcopy(links))


def synthetic(d=D):
    """Construct records only in memory. Values are deliberately synthetic."""
    rows, anchors = [], set()
    model = {name: hex_digest(name) for name in FILES}

    def add(kind, data):
        rows.append(dict(kind=kind, data=data))

    add("annotation_insert", dict(datum=True, parallel=True, finish=True))
    for phase in ("initial", "edited"):
        p = B["intent"](d, d["initial_mm" if phase == "initial" else "gauge_mm"])
        add("part", sample_part(d, p, phase, FOLDER/"models", PLATE))
        add("sheet", sample_sheet(d, p, phase, FOLDER/"models"))
    for phase in B["STAGES"]:
        dry = phase.endswith("-empty")
        root = DRY if dry else TOP
        folder = FOLDER/("models" if phase.startswith("saved") else "relocated")
        local, top = {}, {}
        for target, expected in zip((local, top), B["expected_members"](d, p, dry)):
            for i, (role, (file, x, y, z)) in enumerate(expected.items()):
                path = str(folder/file)
                target[role] = dict(id=file.split(".")[0]+"-"+str(i), file=file, path=path, model=path,
                                    occurrence=100+i, parent=None, config="synthetic", revision=d["revision"],
                                    grounded=role in ("L", "root"), pose=pose(x, y, z), status=3, suppression=2,
                                    hidden=False, suppressed=False, virtual_part=False)
        for role, member in local.items():
            top[role] = dict(deepcopy(member), parent=top["root"]["id"], grounded=True,
                             id=top["root"]["id"]+"/"+member["id"])
        if not dry:
            for f in B["QUANTITY"]:
                add("part", sample_part(d, p, phase, folder, f))
            add("sheet", sample_sheet(d, p, phase, folder))
            add("sheet", sample_sheet(d, p, phase, folder, top))
        all_links = []
        for doc, members, mates in zip((BED, root), (local, top), B["expected_mates"](dry)):
            links = []
            for i, (key, (kind, a, b)) in enumerate(mates.items()):
                links.append(dict(assembly=doc, name=key, id=i+1, type=kind, locked=kind == 1,
                                  refs=[members[r]["id"] for r in (a, b)], files=[members[r]["file"] for r in (a, b)],
                                  entity_types=[2, 2]))
            all_links.extend(links)
            for step in (["open", "rebuilt"] if doc == BED else ["open", "rebuilt", "lower", "upper"]):
                faces = []
                for link in links:
                    for ref in link["refs"]:
                        m = next(r for r in members.values() if r["id"] == ref)
                        key = (doc, link["name"], ref)
                        faces.append(dict(mate=link["name"], id=link["id"], instance=ref, occurrence=m["occurrence"],
                                          configuration=m["config"], part=m["file"], path=m["path"],
                                          matches=True, maps=True, same=True, status=0, first=key not in anchors,
                                          anchor=hex_digest(repr(key))))
                        anchors.add(key)
                add("references", dict(phase=phase, file=doc, step=step, path=str(folder/doc), pending=0,
                                       doc=model[doc], links=deepcopy(links), faces=faces))
        maximum = d["home_mm"] - d["foot_height_mm"] - p["gauge_mm"]
        minimum = maximum - (d["stroke_mm"] if dry else p["loaded_stroke_mm"])
        add("assembly", dict(phase=phase, path=str(folder/root), local_path=str(folder/BED), pending=0, read_only=True,
                             local_components=list(local.values()), components=list(top.values()), links=deepcopy(all_links),
                             bound=dict(advanced=True, min_mm=minimum, max_mm=maximum, distance_mm=maximum)))
        for sign in (-1, 1):
            add("drag", sample_motion(d, p, phase, sign, top, links))
        for stop in ("start", "lower", "upper"):
            add("interference", dict(phase=phase, stop=stop, count=0, returned=0, coincidence=False, subassemblies=False))
    return rows, model


def stream(rows):
    out = [dict(stage="rebuild", details=dict(ok=True, pending=0))]
    for row in rows:
        kind, d = row["kind"], row["data"]
        if kind == "assembly":
            out.append(dict(stage="bridge_local_scope", details=dict(phase=d["phase"], path=d["local_path"],
                                                                   count=8, read_only=True, pending=0)))
            for field, label in (("local_components", "bridge_local_member"), ("components", "bridge_member")):
                out.extend(dict(stage=label, details=dict(phase=d["phase"], component=m)) for m in d[field])
        if kind == "references":
            out.extend(dict(stage="bridge_face", details=dict(phase=d["phase"], file=d["file"],
                                                              step=d["step"], result=m)) for m in d["faces"])
        if kind == "drag":
            out.extend(dict(stage="bridge_sample", details=s) for s in d["samples"])
        out.append(dict(stage="bridge", details=row))
    return out


class BoltedTests(unittest.TestCase):
    def setUp(self):
        self.rows, self.model = synthetic()

    def pick(self, kind, **match):
        return next(e["data"] for e in self.rows if e["kind"] == kind and
                    all(e["data"].get(k) == value for k, value in match.items()))

    def reject(self, query, path, value):
        item = self.pick(**query)
        for key in path[:-1]:
            item = item[key]
        key = path[-1]
        old = item[key]
        try:
            item[key] = value
            with self.subTest(query=query, path=path), self.assertRaises(ValueError):
                # Mutate the event and result streams together, so the
                # engineering check has to reject the observation itself.
                B["review"](D, self.rows, stream(self.rows), self.model)
        finally:
            item[key] = old

    def test_complete_and_alternate(self):
        for d in (D, dict(D, length_mm=152, width_mm=76, home_mm=105, initial_mm=18.5,
                          revision="Alt", gauge_mm=22, bolt_y_mm=24, stroke_mm=33)):
            P["validate"](d)
            rows, model = synthetic(d)
            B["review"](d, rows, stream(rows), model)
            self.assertEqual(sum(len(e["data"]["samples"]) for e in rows if e["kind"] == "drag"), 144)
            self.assertEqual(sum(len(e["data"]["faces"]) for e in rows if e["kind"] == "references"), 368)

    def test_planning(self):
        r = PLAN["planning"](HERE / "bolted")
        self.assertEqual((r["status"], r["native_readback"], r["engineering_release"]), ("UNVERIFIED", False, False))
        p = r["revised"]
        self.assertEqual((p["loaded_stroke_mm"], p["empty_stroke_mm"], p["thread_engagement_mm"]), (27, 32, 10.5))
        self.assertEqual(len(r["planned"]["folder_files"]), 13)
        from math import pi
        volume = (142*72-8**2*pi-4*3.3**2*pi)*21 - 4*(5.5**2-3.3**2)*pi*6.5
        self.assertAlmostEqual(p["parts"][PLATE]["volume_mm3"], volume)
        self.assertAlmostEqual(p["parts"][FOOT]["volume_mm3"], 18*72*32 - 2*pi*(2.5**2*4 + 3**2*16))
        self.assertAlmostEqual(p["parts"][BOLT]["volume_mm3"], pi*(9*25 + 25*6))

    def test_bad_variants(self):
        for change in (dict(home_mm=77), dict(home_mm=True), dict(stroke_mm=29), dict(foot_height_mm=21),
                       dict(foot_width_mm=14), dict(bolt_y_mm=16), dict(bolt_y_mm=29), dict(initial_mm=17),
                       dict(gauge_mm=24), dict(bolt_y_mm=1e50), dict(schema=1), dict(schema=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                P["validate"]({**D, **change})
        with self.assertRaisesRegex(ValueError, "empty range"):
            PLAN["planning"](HERE / "short")

    def test_features_and_geometry(self):
        for file, path, value in (
                (PLATE, ["axial_mm", 2, 3], 14), (FOOT, ["axial_mm", 0, 2], 6), (BOLT, ["spans_mm", 2], 25),
                (PLATE, ["features", 2, "id"], 500), (PLATE, ["sketches", 1, "status"], 2),
                (PLATE, ["equations", 1, "expression"], "21mm"), (GUIDE, ["centroid_mm", 2], 0)):
            self.reject(dict(kind="part", phase="relocated", file=file), path, value)

    def test_rebuild_and_identity(self):
        for path, value in ((["faces", 1, "anchor"], "0"*64), (["faces", 1, "same"], False),
                            (["faces", 2, "maps"], False), (["faces", 2, "status"], 1),
                            (["faces", 9, "occurrence"], 666), (["links", 9, "locked"], False),
                            (["pending"], 1), (["links", 0, "refs", 1], "unknown"),
                            (["doc"], "c"*64), (["faces", 0, "path"], str(FOLDER/"models"/PLATE))):
            self.reject(dict(kind="references", file=BED, step="rebuilt", phase="relocated"), path, value)
        for path, value in ((["local_components", 0, "grounded"], False), (["components", 4, "id"], "Other/F"),
                            (["bound", "min_mm"], 24), (["components", 6, "pose", 10], .011)):
            self.reject(dict(kind="assembly", phase="saved-empty"), path, value)

    def test_drag(self):
        for i, k, v in ((3, "reply", False), (13, "reply", True), (14, "command_mm", 0),
                        (4, "seat", [0]*16), (17, "pose", pose(0, 0, 93)), (16, "ram_fixed", True),
                        (0, "gap_mm", 0), (15, "delta_mm", -1), (3, "ram_id", 42)):
            self.reject(dict(kind="drag", phase="relocated-empty", sign=-1), ["samples", i, k], v)
        self.reject(dict(kind="interference", phase="relocated", stop="upper"), ["returned"], 1)

    def test_drawing(self):
        for path, value in ((["dimensions", 1, "position", 0], .285), (["dimensions", 0, "name"], "copied"),
                            (["dimensions", 6, "mm"], 121), (["dimensions", 7, "dangling"], True),
                            (["dimensions", 4, "overridden"], True), (["gtols", 0, "values", 2], "B"),
                            (["views", 1, "stale"], True), (["state"], "A")):
            self.reject(dict(kind="sheet", phase="saved", file=SHEET), path, value)
        for path, value in ((["balloons", 5, "position", 0], .15356), (["balloons", 5, "leaders", 0, 0], .15),
                            (["balloons", 5, "linked"], False), (["rows", 2, "count"], 3),
                            (["rows", 2, "cells", 3], "6"), (["views", 4, "cut", "line", 0], 0)):
            self.reject(dict(kind="sheet", phase="saved", file=DRAW), path, value)

    def test_section_endpoints_and_direction(self):
        for file, i in ((SHEET, 3), (DRAW, 3), (DRAW, 4)):
            query = dict(kind="sheet", phase="relocated", file=file)
            path = ["views", i, "cut", "line"]
            line = self.pick(**query)["views"][i]["cut"]["line"]
            for j in range(12):
                self.reject(query, path+[j], line[j]+.009)
            for value in (line[:1], line[:9], line+[0], line[6:]+line[:6]):
                self.reject(query, path, value)

    def test_balloons_require_complete_occurrence_and_view(self):
        query = dict(kind="sheet", phase="relocated", file=DRAW)
        for i, k, value in ((0, "instance", "FOREIGN/Foot-0"), (0, "view", "absent"),
                            (0, "view", "front"), (2, "view", "B"), (5, "view", "C"),
                            (5, "instance", "Foreign/Ram-1"), (5, "instance", "Ram-1"),
                            (2, "instance", "Press-1/"+self.pick(kind="assembly", phase="saved")["components"][7]["id"]),
                            (1, "leaders", [])):
            self.reject(query, ["balloons", i, k], value)
        self.reject(query, ["loaded", 1], str(FOLDER/"relocated"/"Unrelated.SLDPRT"))

    def test_native_attachment_edges(self):
        query = dict(kind="sheet", phase="relocated", file=SHEET)
        for key, wrong in (("gtols", 0), ("finishes", 0), ("datums", .021)):
            start = [key, 0, "attachment"]
            self.reject(query, start+["edges"], [[-.071,.036,wrong,-.071,-.036,wrong]])
            self.reject(query, start+["edges"], [None])
            self.reject(query, start+["edges", 0, 0], .071)
            self.reject(query, start+["dangling"], True)
            self.reject(query, start+["attachments"], 2)
        # A reversed edge retains its geometric identity.
        g = self.pick(**query)["gtols"][0]["attachment"]
        g["edges"][0] = g["edges"][0][3:]+g["edges"][0][:3]
        B["review"](D, self.rows, stream(self.rows), self.model)

    def test_readback_rejects_native_layout_defects(self):
        for phase in ("initial", "edited", "saved", "relocated"):
            page = self.pick(kind="sheet", phase=phase, file=SHEET)
            page["dimensions"][-1]["position"][0] = .249
            page["datums"][0]["attachment"]["position"][0] = .253
        for phase in ("saved", "relocated"):
            page = self.pick(kind="sheet", phase=phase, file=DRAW)
            page["views"][4]["box"] = [.168,.036,.246,.076]
            note = page["balloons"][-1]
            note["position"] = [.2345,.0945,0]
            note["leaders"] = [[.2333,.09636,0,.2345,.123,0]]
        report = B["components"](D, self.rows, stream(self.rows), self.model)
        self.assertEqual(report["drawings"]["status"], "FAIL")
        faults = report["drawings"]["issues"]
        self.assertEqual(len(faults), 8)
        for reason, count in (("datum A", 4), ("ram balloon", 2), ("title block", 2)):
            self.assertEqual(sum(reason in issue for issue in faults), count)
        for key in ("assembly", "model", "motion"):
            self.assertEqual(report[key]["status"], "CONSISTENT")
        self.assertEqual(report["assembly"]["counts"]["mate_faces"], 368)
        self.assertEqual(report["motion"]["counts"]["frames"], 144)
        with self.assertRaises(ValueError):
            B["require_clean"](report)

    def test_scope_dependency_and_trace_binding(self):
        self.pick(kind="references", phase="saved", file=BED, step="open")["pending"] = 1
        report = B["components"](D, self.rows, stream(self.rows), self.model)
        self.assertEqual(report["assembly"]["status"], "FAIL")
        self.assertEqual(report["motion"]["status"], "UNVERIFIED")
        events = stream(deepcopy(self.rows))
        record = next(e for e in events if e["stage"] == "bridge" and e["details"]["kind"] == "sheet")
        record["details"]["data"]["views"][3]["cut"]["line"][0] = .009
        with self.assertRaisesRegex(ValueError, "event stream"):
            B["components"](D, self.rows, events, self.model)

    def test_missing_or_forged_trace(self):
        events = stream(self.rows)
        with self.assertRaises(ValueError):
            B["review"](D, self.rows, events[1:], self.model)
        with self.assertRaises(ValueError):
            B["review"](D, self.rows, [e for e in events if e["stage"] != "bridge_face"], self.model)
        self.rows.pop()
        with self.assertRaises(ValueError):
            B["review"](D, self.rows, stream(self.rows), self.model)


class CaptureTests(unittest.TestCase):
    def setUp(self):
        space = TemporaryDirectory()
        self.addCleanup(space.cleanup)
        self.out = Path(space.name).resolve()
        self.lab = self.out/"lab"
        self.lab.mkdir()
        self.events = self.lab/"events.jsonl"
        self.exit = self.lab/"bridge-exit.json"

    def seal(self, trace):
        raw = b"".join((json.dumps(e)+"\n").encode() for e in trace+[dict(stage="exit_observed")])
        self.events.write_bytes(raw + b'{"stage":"complete"}\n')
        ack = dict(event_bytes=len(raw), event_sha256=sha256(raw).hexdigest(), exited=True,
                   exit_code=0, rcw_remaining=0, session_removed=True, close_posted=True,
                   release_quiet=True, operation_error=False, engineering_release=False)
        self.exit.write_text(json.dumps(ack), encoding="utf-8")

    def test_worker_prefix(self):
        self.seal([])
        B["exit_prefix"](self.lab)
        ack = json.loads(self.exit.read_bytes())
        for patch in (dict(exit_code=-1073740940), dict(operation_error=True), dict(rcw_remaining=1),
                      dict(exit_code=False), dict(exited=False), dict(release_quiet=False), dict(event_bytes=1)):
            self.exit.write_text(json.dumps({**ack, **patch}), encoding="utf-8")
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                B["exit_prefix"](self.lab)
        self.seal([])
        self.events.write_bytes(self.events.read_bytes().replace(b"complete", b"failure"))
        with self.assertRaisesRegex(ValueError, "suffix"):
            B["exit_prefix"](self.lab)
        self.seal([])
        (self.lab/"bridge-incomplete.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "incomplete"):
            B["exit_prefix"](self.lab)

    def test_runner_preserves_original_exception_and_partial_capture(self):
        # Call the public wrapper with a stubbed implementation. No tool,
        # application, registry query or process is involved.
        wrapper = runpy.run_path(str(HERE.parent/"advanced/run.py"))["run"]
        def partial(a, archive):
            archive.append(self.out)
            self.events.write_bytes(b'{"stage":"failure"}\n')
            raise RuntimeError("capture interrupted")
        wrapper.__globals__["_run"] = partial
        with self.assertRaisesRegex(RuntimeError, "capture interrupted"):
            wrapper(None)
        capture = self.out/"bridge-capture.json"
        digest = P["digest"](capture)
        data = json.loads(capture.read_bytes())
        self.assertIn("lab/worker.json", data["missing"])
        self.assertEqual(data["error"]["kind"], "RuntimeError")
        self.assertEqual(PLAN["inspect"](self.out, digest)["status"], "FAIL")
        self.events.write_bytes(b'{"stage":"complete"}\n')
        self.assertIn("evidence changed", PLAN["inspect"](self.out, digest)["issues"])
        with self.assertRaisesRegex(ValueError, "digest"):
            PLAN["inspect"](self.out, "0"*64)
        with self.assertRaises(FileExistsError):
            P["capture"](self.out, RuntimeError("second attempt"))

    def test_historical_incident_never_upgraded(self):
        self.events.write_bytes(b'{"stage":"open","details":{"file":"Press.SLDASM","w":32}}\n'
                                b'{"stage":"bridge_finding","details":"foreign reference"}\n')
        for host in ("worker", "supervisor"):
            (self.lab/(host+".json")).write_text(
                json.dumps(dict(sw_exit_hex="0xC0000374", sw_exit_code=-1073740940, worker_exit_code=2)), encoding="utf-8")
        report = PLAN["inspect"](self.out, P["digest"](self.events))
        self.assertEqual((report["status"], report["host_status"], report["worker_exit_code"]), ("FAIL", "FAIL", 2))
        self.assertEqual(report["supervisor_exit_hex"], "0xC0000374")
        self.assertEqual(report["warnings"][0]["w"], 32)
        self.assertEqual(report["findings"], ["foreign reference"])
        self.assertFalse(report["engineering_release"])

    def test_stage_output_and_relocated_tamper(self):
        source = self.out/"reviewed-copy"
        source.mkdir()
        (source/"bridge.json").write_bytes((HERE/"bolted/bridge.json").read_bytes())
        files = P["inventory"](source)
        for folder, names in (("models", FILES), ("relocated", FILES), ("prior", P["PRIOR"])):
            path = self.lab/folder
            path.mkdir()
            for name in names:
                (path/name).write_bytes((name+("old" if folder == "prior" else "")).encode())
        records, model = synthetic()
        self.seal(stream(records))
        data = dict(operation="bridge-issue", engineering_release=False, manual_drag_verified=False, sha256=model,
                    bridge=dict(revision=D["revision"], records=records, input=files, relocated=model,
                                previous=P["scan"](self.lab/"prior", P["PRIOR"]), issues=[]))
        P["check_output"](self.out, data, files)
        # Valid model-side evidence cannot stand in for a process supervisor.
        with self.assertRaisesRegex(ValueError, "missing or partial"):
            P["capture"](self.out, None)
        (self.lab/"relocated"/BOLT).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "source or output"):
            P["check_output"](self.out, data, files)


if __name__ == "__main__":
    unittest.main()
