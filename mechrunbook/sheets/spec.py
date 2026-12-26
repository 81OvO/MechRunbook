"""Review user-supplied intent against a regenerated dimension scheme."""
from math import dist, isclose
import re

from .. import solid
from ..drawing.engine import _label
from ..machine.expressions import number
from ..machine.graph import digest
from ..solid.spec import fields, identifier, require
from .geometry import AXES, PLANES, extract, measure, recommend


def references(ledger):
    catalog = {}
    for i, key in enumerate(sorted(ledger["parts"]), 1):
        ids = sorted(k for k, v in ledger["instances"].items() if v["part"] == key)
        catalog[key] = dict(item=i, part=key, quantity=len(ids), instances=ids,
                            mass_kg=sum(ledger["instances"][k]["mass_kg"] for k in ids))
    return catalog


def _datums(measured):
    faces, axis = measured["faces"], measured["round_axis"]
    if axis:
        outer = [name for name, row in faces.items() if row.get("side") == "external" and row["axis"] == axis]
        if outer and axis+"-" in faces:
            return dict(A=outer[0], B=axis+"-")
    u, v, w = PLANES[measured["primary"]]
    keys = [AXES[i]+"-" for i in (w,u,v)]
    return dict(zip("ABC",keys)) if all(k in faces for k in keys) else {}


def inspect(model):
    """Propose references without inventing tolerances, material or process intent."""
    raw, ledger = extract(model)
    revision = ledger["revision"]
    parts, bom = {}, []
    for key, row in references(ledger).items():
        recipe = raw["parts"][key]["solid"]
        measures = measure(solid.shape(recipe))
        dims = [dict(ref=k, nominal_mm=round(v["mm"],8), deviations_mm=None,
                     role=("functional" if k.endswith(".D") else "machining") if v["driving"] else "reference")
                for k,v in measures["references"].items()]
        number = "P-%03d" % row["item"]
        parts[key] = dict(revision=revision, number=number, title=key, geometry_sha256=digest(recipe),
                          views=recommend(measures), dimensions=dims, datums=_datums(measures),
                          controls=[], finish=[], material=None, notes=[], labels_mm={})
        bom.append(dict(row, number=number, revision=revision))
    placements = {k:dict(part=v["part"], xyz_mm=v["xyz_mm"], basis=v["basis"])
                  for k,v in ledger["instances"].items()}
    assembly = dict(revision=revision, number="A-001", title="Assembly", bom=bom, placements=placements,
                    notes=[], labels_mm={})
    return dict(schema=1, revision=revision, model=raw, model_sha256=ledger["model_sha256"],
                parts=parts, assembly=assembly)


def _array(values, count, limit):
    require(type(values) is list and len(values) == count and all(abs(number(v)) <= limit for v in values),
            f"expected {count} bounded numerical values")


def _rows(rows, limit=64):
    require(type(rows) is list and len(rows) <= limit, f"expected at most {limit} rows")
    return rows


def _common(sheet):
    _label(sheet["title"], "title", 42)
    _label(sheet["number"], "number", 16, True)
    _label(sheet["revision"], "revision", 8, True)
    for note in _rows(sheet["notes"], 8):
        _label(note, "technical note", 52)
    require(type(sheet["labels_mm"]) is dict, "expected label positions keyed by feature or instance")
    for position in sheet["labels_mm"].values():
        _array(position, 2, 1e5)


class Audit:
    def __init__(self, name):
        self.name = name
        self.issues = []

    def add(self, code, where, pending=False, **data):
        self.issues.append(dict(code=code, where=where, status="UNVERIFIED" if pending else "FAIL", **data))

    def status(self):
        if any(issue["status"] == "FAIL" for issue in self.issues):
            return "FAIL"
        return "UNVERIFIED" if self.issues else "PASS"


def validate(data, ledger):
    fields(data, {"schema","revision","model","model_sha256","parts","assembly"})
    require(type(data["schema"]) is int and data["schema"] == 1, "expected sheets schema 1")
    _label(data["revision"], "revision", 8, True)
    require(type(data["model_sha256"]) is str and re.fullmatch("[0-9a-f]{64}",data["model_sha256"]),
            "invalid model SHA-256")
    require(type(data["parts"]) is dict and data["parts"].keys() == ledger["parts"].keys(),
            "each model part requires one sheet")
    require(1 <= len(data["parts"]) <= 32, "use one to 32 part sheets")
    assembly = data["assembly"]
    fields(assembly, {"number","revision","title","placements","bom","notes","labels_mm"})
    _common(assembly)
    for key, sheet in data["parts"].items():
        identifier(key)
        fields(sheet, {"number","revision","title","geometry_sha256","views","dimensions",
                       "datums","controls","finish","material","notes","labels_mm"})
        _common(sheet)
        require(type(sheet["geometry_sha256"]) is str and re.fullmatch("[0-9a-f]{64}",sheet["geometry_sha256"]),
                "invalid recipe SHA-256")
        if sheet["material"] is not None:
            _label(sheet["material"], "material", 32)
        view = sheet["views"]
        fields(view, {"primary","section_mm","detail"})
        require(type(view["primary"]) is str and view["primary"] in PLANES, "invalid primary view")
        require(abs(number(view["section_mm"])) <= 1e8, "invalid cut coordinate")
        fields(view["detail"], {"center_mm","radius_mm"})
        _array(view["detail"]["center_mm"],2,1e8)
        require(1e-5 <= number(view["detail"]["radius_mm"]) <= 1e8,"invalid detail radius")


def assembly_check(data, ledger, audit):
    spec = data["assembly"]
    if data["model_sha256"] != ledger["model_sha256"]:
        audit.add("stale_model", "model_sha256")
    if not (ledger["revision"] == data["revision"] == spec["revision"]):
        audit.add("revision_mismatch", "assembly")
    numbers = [sheet["number"].casefold() for sheet in [spec,*data["parts"].values()]]
    if len(set(numbers)) != len(numbers):
        audit.add("duplicate_drawing_number", "assembly")
    placements = spec["placements"]
    require(type(placements) is dict, "expected placement table")
    if placements.keys() != ledger["instances"].keys():
        audit.add("instance_set", "placements")
    for name, item in sorted(placements.items()):
        fields(item, {"part","xyz_mm","basis"})
        _array(item["xyz_mm"],3,1e8)
        require(len(_rows(item["basis"],3)) == 3, "basis needs three columns")
        for column in item["basis"]:
            _array(column,3,1)
        actual = ledger["instances"].get(name)
        if not actual or item["part"] != actual["part"] or dist(item["xyz_mm"],actual["xyz_mm"]) > 1e-6 or \
                dist(sum(item["basis"],[]),sum(actual["basis"],[])) > 1e-8:
            audit.add("placement_mismatch",name)
    catalog = references(ledger)
    seen = set()
    for row in _rows(spec["bom"]):
        fields(row, {"item","part","quantity","instances","mass_kg","number","revision"})
        key = identifier(row["part"])
        if key not in catalog or key in seen:
            audit.add("unexpected_or_repeated_item", key)
            continue
        seen.add(key)
        match = catalog[key]
        sheet = data["parts"][key]
        if (type(row["quantity"]) is not int or type(row["item"]) is not int
                or row["item"] != match["item"] or row["quantity"] != match["quantity"]
                or row["instances"] != match["instances"]
                or not isclose(number(row["mass_kg"]),match["mass_kg"],rel_tol=1e-8)
                or row["number"] != sheet["number"] or row["revision"] != sheet["revision"]):
            audit.add("bill_mismatch", key)
    for key in sorted(catalog.keys()-seen):
        audit.add("missing_bill_item", key)
    if not spec["notes"]:
        audit.add("missing_assembly_notes","notes",True)
    return catalog


def _dimensions(spec, measured, audit):
    expected = measured["references"]
    seen = set()
    for row in _rows(spec["dimensions"],256):
        fields(row, {"ref","nominal_mm","role","deviations_mm"})
        key, role = row["ref"],row["role"]
        _label(key,"dimension reference",16,True)
        require(role in ("functional","machining","reference"),"invalid dimension role")
        nominal = number(row["nominal_mm"])
        dev = row["deviations_mm"]
        if dev is not None:
            _array(dev,2,1e7)
            if dev[0] >= dev[1] or nominal+dev[0] <= 0:
                audit.add("invalid_limits",key)
        if key not in expected:
            audit.add("unknown_dimension",key)
            continue
        if key in seen:
            audit.add("duplicate_dimension",key)
        seen.add(key)
        truth = expected[key]
        if not isclose(nominal,truth["mm"],rel_tol=1e-10,abs_tol=1e-6):
            audit.add("nominal_mismatch",key,measured_mm=truth["mm"],nominal_mm=nominal)
        if truth["driving"]:
            if role == "reference":
                audit.add("missing_driving_dimension",key)
            elif dev is None:
                audit.add("tolerance_pending",key,True)
        elif role != "reference" or dev is not None:
            audit.add("overconstrained_chain",key)
    for key in sorted(expected.keys()-seen):
        if expected[key]["driving"]:
            audit.add("missing_dimension",key)


def _controls(spec, measured, audit):
    faces, datums = measured["faces"], spec["datums"]
    require(type(datums) is dict and datums.keys() <= set("ABC"), "use datum names A, B, C")
    require(all(type(v) is str for v in datums.values()), "invalid datum surface")
    if not datums:
        audit.add("datum_pending","datums",True)
    if set(datums) != set("ABC"[:len(datums)]) or len(set(datums.values())) != len(datums):
        audit.add("duplicate_or_gapped_datum","datums")
    for letter, key in sorted(datums.items()):
        if key not in faces:
            audit.add("missing_datum_surface",letter)
    datum_faces = [faces[k] for k in datums.values() if k in faces]
    if len({r["axis"] for r in datum_faces if r["kind"] == "plane"}) < sum(
            r["kind"] == "plane" for r in datum_faces):
        audit.add("dependent_datum_planes","datums")
    if not spec["controls"]:
        audit.add("geometric_controls_pending","controls",True)
    seen = set()
    for row in _rows(spec["controls"]):
        fields(row, {"feature","kind","limit_mm","datums"})
        key, kind, ds = row["feature"],row["kind"],row["datums"]
        _label(key,"feature",12)
        require(kind in ("position","flatness","parallelism","perpendicularity","runout","cylindricity"),
                "unsupported geometric control")
        require(0 < number(row["limit_mm"]) <= 1e4, "expected a positive geometric tolerance")
        require(all(type(d) is str and d in ("A","B","C") for d in _rows(ds,3)), "invalid datum sequence")
        if (key,kind) in seen:
            audit.add("duplicate_control",key)
        seen.add((key,kind))
        if key not in faces or any(datums.get(d) not in faces for d in ds):
            audit.add("control_reference",key)
            continue
        target = faces[key]
        refs = [faces[datums[d]] for d in ds]
        valid = len(set(ds)) == len(ds) and key not in [datums[d] for d in ds]
        if kind in ("flatness","cylindricity"):
            valid &= not ds and target["kind"] == ("plane" if kind == "flatness" else "cylinder")
        elif kind == "position":
            valid &= (target["kind"] == "cylinder" and ds == list("ABC")
                      and all(r["kind"] == "plane" for r in refs)
                      and len({r["axis"] for r in refs}) == 3 and refs[0]["axis"] == target["axis"])
        elif len(ds) != 1:
            valid = False
        elif kind == "runout":
            valid &= (target["kind"] == refs[0]["kind"] == "cylinder" and target["axis"] == refs[0]["axis"]
                      and all(abs(a-b) < 1e-7 for i,(a,b) in enumerate(zip(
                          target["center_mm"],refs[0]["center_mm"])) if AXES[i] != target["axis"]))
        else:
            parallel = (target["axis"] == refs[0]["axis"]) == (target["kind"] == refs[0]["kind"])
            valid &= parallel == (kind == "parallelism")
        if not valid:
            audit.add("geometric_control_conflict",key)
    if not spec["finish"]:
        audit.add("finish_pending","finish",True)
    seen = set()
    for row in _rows(spec["finish"]):
        fields(row, {"feature","ra_um"})
        key = row["feature"]
        _label(key,"feature",12)
        require(0 < number(row["ra_um"]) <= 1e4, "expected positive Ra in micrometres")
        if key in seen or key not in faces:
            audit.add("finish_reference",key)
        seen.add(key)


def part_check(spec, raw, revision, measured, audit):
    if spec["geometry_sha256"] != digest(raw["solid"]):
        audit.add("stale_geometry","solid")
    if spec["revision"] != revision:
        audit.add("revision_mismatch","sheet")
    if not spec["material"]:
        audit.add("material_pending","material",True)
    if not spec["notes"]:
        audit.add("technical_notes_pending","notes",True)
    for reason in measured["unresolved"]:
        audit.add(reason,"geometry",True)
    _dimensions(spec,measured,audit)
    _controls(spec,measured,audit)

