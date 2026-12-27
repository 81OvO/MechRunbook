"""Named STEP products and occurrences, with closed-loop XCAF readback."""

from io import BytesIO
from math import dist, isclose
import re

from OCP.STEPCAFControl import STEPCAFControl_Reader, STEPCAFControl_Writer
from OCP.TCollection import TCollection_ExtendedString
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDocStd import TDocStd_Document
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ShapeTool
from OCP.collections import Sequence_TDF_Label

from ..agent.cli import _digest, _json
from ..solid import kernel as k
from ..solid.spec import require
from .geometry import inspect, intersection, locate, volume
from .model import matrix


def _document():
    doc = TDocStd_Document(TCollection_ExtendedString("XmlXCAF"))
    return doc, XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())


def _name(label, text):
    TDataStd_Name.Set_s(label, TCollection_ExtendedString(text))
    return label


def _read_name(label):
    attr = TDataStd_Name()
    require(label.FindAttribute(TDataStd_Name.GetID_s(), attr), "missing STEP name")
    return attr.Get().ToExtString()


def _canonical(data):
    # The writer uses a clock and a process-wide usage counter. Renumber only
    # that counter, preserving all labels and references despite line wrapping.
    data, count = re.subn(rb"(?<=FILE_NAME\('Open CASCADE Shape Model',')"
                          rb"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?=')", b"2000-01-01T00:00:00", data)
    require(count == 1, "unexpected STEP timestamp")
    serial = iter(range(1, 10000))

    def usage(m):
        return (b"NEXT_ASSEMBLY_USAGE_OCCURRENCE('" + str(next(serial)).encode()
                + b"','" + m[1] + b"','',#" + m[2] + b",#" + m[3] + b",$);")

    data, n = re.subn(rb"NEXT_ASSEMBLY_USAGE_OCCURRENCE\s*\(\s*'\d+'\s*,\s*'([A-Za-z0-9_]+)'"
                      rb"\s*,\s*''\s*,\s*#(\d+)\s*,\s*#(\d+)\s*,\s*\$\s*\);", usage, data)
    require(n > 0 and n == data.count(b"NEXT_ASSEMBLY_USAGE_OCCURRENCE("), "unexpected STEP usages")
    return data


def _serialize(nodes, parts):
    doc, tree = _document()
    labels, variants = {}, {}

    def product(node):
        code = node["product"]
        if node["kind"] == "part":
            if code not in labels:
                label = tree.NewShape()
                tree.SetShape(label, parts[code]["body"])
                labels[code] = _name(label, code)
            return code
        entries = []
        for child in node["children"]:
            row = nodes[child]
            entries.append((child.split("/")[-1], product(row), row["local"]))
        key = _digest(_json([[name, item, matrix(t)] for name, item, t in entries]))
        catalog = variants.setdefault(code, {})
        if key not in catalog:
            variant = code if not catalog else code + "-" + str(len(catalog) + 1)
            catalog[key] = variant
            parent = labels[variant] = _name(tree.NewShape(), variant)
            for name, item, t in entries:
                _name(tree.AddComponent(parent, labels[item], TopLoc_Location(t)), name)
        node["product"] = catalog[key]
        return node["product"]

    product(nodes[""])
    tree.UpdateAssemblies()
    writer = STEPCAFControl_Writer()
    writer.SetNameMode(True)
    stream = BytesIO()
    require(writer.Transfer(doc) and writer.WriteStream(stream) == k.IFSelect_RetDone, "STEP export failed")
    return _canonical(stream.getvalue())


def _check_body(product, shape):
    original = product["data"]
    measured = k.metrics(shape)
    shared = volume(intersection(product["body"], shape))
    require(dist(measured["bounds_mm"], original["bounds_mm"]) < 1e-5 and
            dist(measured["centroid_mm"], original["centroid_mm"]) < 1e-5 and
            all(isclose(v, original["volume_mm3"], rel_tol=1e-7, abs_tol=1e-10)
                for v in (measured["volume_mm3"], shared)), "STEP solid mismatch")
    datums, _ = inspect(shape, product["selectors"])
    for name, datum in datums.items():
        before = original["datums"][name]
        require(datum.keys() == before.keys(), "STEP datum mismatch")
        for key, value in datum.items():
            known = before[key]
            if type(value) is list:
                require(dist(value, known) < 1e-5, "STEP datum placement changed")
            elif type(value) is float:
                require(isclose(value, known, abs_tol=1e-6, rel_tol=1e-7), "STEP datum dimension changed")
            else:
                require(value == known, "STEP datum identity changed")
    return dict(measured, common_mm3=shared, datums=datums)


def _readback(data, nodes, parts, placed):
    doc, tree = _document()
    reader = STEPCAFControl_Reader()
    reader.SetNameMode(True)
    require(reader.ReadStream("assembly.step", BytesIO(data)) == k.IFSelect_RetDone and reader.Transfer(doc),
            "STEP import failed")
    labels = Sequence_TDF_Label()
    tree.GetFreeShapes(labels)
    require(labels.Length() == 1, "expected one assembly root")
    solids = sum(1 for _ in k.subshapes(tree.GetShape_s(labels.Value(1)), k.TopAbs_SOLID))
    require(solids == len(placed), "wrong number of exchanged solids")
    products, occurrences, definitions = {}, {}, {}

    def traverse(path, label, world):
        require(path in nodes and nodes[path]["active"] and path not in occurrences, "unexpected STEP path")
        expected = nodes[path]
        code = _read_name(label)
        require(code == expected["product"], "wrong STEP product at " + path)
        if code in definitions:
            require(label.IsEqual(definitions[code]), "duplicate STEP product definition")
        definitions[code] = label
        require(all(dist(a, b) < 1e-6 for a, b in zip(matrix(world), matrix(expected["world"]))),
                "wrong STEP frame at " + path)
        occurrences[path] = dict(product=code, world=matrix(world))
        if expected["kind"] == "part":
            require(not tree.IsAssembly_s(label), "expected STEP part")
            shape = tree.GetShape_s(label)
            if code not in products:
                products[code] = _check_body(parts[code], k.one_solid(shape))
            require(dist(k.bounds(locate(shape, world)), placed[path]["data"]["bounds_mm"]) < 1e-5,
                    "wrong STEP bounds at " + path)
            return
        items = Sequence_TDF_Label()
        require(tree.GetComponents_s(label, items) and items.Length() == len(expected["children"]),
                "changed STEP assembly")
        for i in range(1, items.Length() + 1):
            item, target = items.Value(i), TDF_Label()
            require(tree.GetReferredShape_s(item, target), "broken STEP reference")
            name = _read_name(item)
            child = (path + "/" if path else "") + name
            traverse(child, target, world.Multiplied(tree.GetLocation_s(item).Transformation()))

    traverse("", labels.Value(1), k.gp_Trsf())
    require(occurrences.keys() == {p for p, n in nodes.items() if n["active"]}, "missing STEP occurrence")
    occurrences["/"] = occurrences.pop("")
    return dict(solids=solids, products=products, occurrences=occurrences)


def exchange(nodes, parts, placed):
    with k.STEP_LOCK:
        printers = [(p, p.GetTraceLevel()) for p in k.Message.DefaultMessenger_s().Printers()
                    if isinstance(p, k.Message_PrinterOStream)]
        try:
            for printer, _ in printers:
                printer.SetTraceLevel(k.Message_Fail)
            data = _serialize(nodes, parts)
            return data, _readback(data, nodes, parts, placed)
        finally:
            for printer, level in printers:
                printer.SetTraceLevel(level)
