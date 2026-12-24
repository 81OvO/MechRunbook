"""Inspect the saved screw-servo graph offline. No executable content is loaded."""
import argparse
import io
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile

from axis_plant import CASES, decode, digest, read, reduce_mechanism, require


def graph(h, closed, r):
    # Inputs are in destination-port order. Sensor outputs are numbered from 1.
    blocks = {}

    def add(name, kind, inputs="", **params):
        blocks[name] = (kind, inputs.split(), params)

    for name, t, start, end in (("Advance", .020, 0, .003), ("Reverse", .250, 0, -.005),
                                ("Enable", .500, 1, int(closed)), ("Load", .500, 0, -40),
                                ("Unload", .600, 0, 40)):
        add(name, "Step", Time=t, InitialValue=start, FinalValue=end, SampleTime=h)
    for name, src in (("Sense", "Sensors"), ("Older", "Sense"), ("PreviousCurrent", "Current")):
        add(name, "UnitDelay", src, InitialCondition=0, SampleTime=h)
    for name, inputs in (("Target", "Advance Reverse"), ("Disturbance", "Load Unload"),
                         ("Current", "Increment Memory")):
        add(name, "Sum", inputs, Inputs="++")
    for name, inputs in (("PositionChange", "Sense Older"), ("Error", "Target Sense"),
                         ("Request", "Proportional Damping"), ("Armature", "Voltage BackEMF")):
        add(name, "Sum", inputs, Inputs="+-")
    a = math.exp(-2*h/.004)
    for name, src, gain in (("Angle", "Sensors", 1/r), ("Omega", "Speed", 1/r),
                            ("Speed", "PositionChange", 1/h), ("AngleError", "Error", 1/r),
                            ("Proportional", "AngleError", 2), ("Damping", "Omega", .018),
                            ("BackEMF", "Omega", .05), ("Increment", "Armature", (1-a)/2),
                            ("Memory", "PreviousCurrent", a), ("Torque", "Current", .05)):
        add(name, "Gain", src, Gain=gain)
    add("Supply", "Saturate", "Request", LowerLimit=-12, UpperLimit=12)
    add("Voltage", "Product", "Supply Enable", Inputs="**")
    add("Commands", "Mux", "Torque Disturbance", Inputs="2")
    add("Adams", "M-S-Function", "Commands", FunctionName="mr_adams_aei_refined",
        Parameters="fullfile(getenv('MR_AXIS_CASE'),'config.json'),getenv('MR_AXIS_ROOT'),"
                   "fullfile(getenv('MR_AXIS_CASE'),'model'),100")
    add("Sensors", "Demux", "Adams", Outputs="3")
    add("Log", "Mux", "Target Sensors Sense Speed Angle Omega Voltage Current Torque "
        "Disturbance Sensors:2 Sensors:3 Enable", Inputs="13")
    add("Observe", "ToWorkspace", "Log", VariableName="trace", MaxDataPoints="inf", SaveFormat="Array")
    return blocks


def params(element):
    pairs = [(p.attrib["Name"], p.text) for p in element.findall("P")]
    require(len(dict(pairs)) == len(pairs), "Duplicate block property")
    return dict(pairs)


def verify_graph(root, expected):
    require(root.tag == "System", "Missing root System")
    ids, wires, actual = {}, {}, {}
    defaults = {"InitialValue": "0", "FinalValue": "1", "InitialCondition": "0", "SaveFormat": "Array"}
    for b in root.findall("Block"):
        name, kind, sid = (b.attrib[k] for k in ("Name", "BlockType", "SID"))
        require(sid.isdigit() and sid not in ids and name in expected and name not in ids.values(),
                "Unexpected or duplicate SLX block")
        ids[sid] = name
        typ, inputs, want = expected[name]
        require(kind == typ and set(b.attrib) == {"Name", "BlockType", "SID"}
                and all(node.tag in ("P", "PortCounts") for node in b), f"Invalid {name}")
        props = params(b)
        if "MSFcnName" in props:
            require("FunctionName" not in props, "Ambiguous function")
            props["FunctionName"] = props.pop("MSFcnName")
        if kind == "Sum":
            props.setdefault("Inputs", "++")
        allowed = {"Position", "ZOrder"}
        if kind == "Mux":
            allowed.add("DisplayOption")
        if kind == "ToWorkspace":
            require(props.pop("SampleTime", "-1") == "-1", "Changed log sampling")
            allowed.add("FixptAsFi")
        require(not set(props) - set(want) - allowed, f"Unexpected property on {name}")
        for key, value in want.items():
            got = props.get(key, defaults.get(key))
            ok = got == value if isinstance(value, str) else (
                got is not None and math.isclose(float(got), value, rel_tol=1e-14, abs_tol=0))
            require(ok, f"Changed {name}.{key}")
        for port, src in enumerate(inputs, 1):
            wires[name, port] = src
    require(set(ids.values()) == set(expected), "Missing SLX blocks")
    for line in root.findall("Line"):
        src = line.findall('.//P[@Name="Src"]')
        dst = line.findall('.//P[@Name="Dst"]')
        require(len(src) == 1 and dst and src[0] in list(line), "Invalid SLX line")
        sid, port = src[0].text.split("#out:")
        source = ids[sid] + ("" if port == "1" else ":" + port)
        for p in dst:
            sid, port = p.text.split("#in:")
            key = (ids[sid], int(port))
            require(key not in actual, "Multiple drivers")
            actual[key] = source
    require(actual == wires, "SLX connection or port order mismatch")
    return len(ids), len(wires)


def inspect_slx(raw, sw, case):
    h, closed = CASES[case]
    r = reduce_mechanism(sw)["m_per_rad"]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        require(len(names) == len(set(n.casefold() for n in names))
                and sum(e.file_size for e in z.infolist()) <= 16 << 20 and z.testzip() is None,
                "Ambiguous, large or damaged SLX package")

        def xml(part):
            buf = z.read(part)
            require(b"<!" not in buf, "Unexpected XML declaration")
            return ET.fromstring(buf)

        def rel(file, key, target, kind):
            items = [el for el in xml(file) if el.get("Id") == key or el.get("Type", "").endswith("/"+kind)]
            require(len(items) == 1 and items[0].get("Target") == target and items[0].get("Id") == key
                    and items[0].get("Type", "").endswith("/"+kind) and not items[0].get("TargetMode"),
                    "Incorrect SLX relationship " + key)

        modern = "simulink/blockDiagram.json" in names
        legacy = "simulink/blockdiagram.xml" in names
        require(modern != legacy, "Unknown or ambiguous SLX diagram")
        if modern:
            rel("_rels/.rels", "blockDiagram", "simulink/blockDiagram.json", "blockDiagram")
            rel("_rels/.rels", "configSetInfo", "simulink/configSetInfo.json", "configSetInfo")
            rel("simulink/_rels/blockDiagram.json.rels", "system_root", "systems/system_root.xml", "system")
            rel("simulink/_rels/configSetInfo.json.rels", "configSet0", "configSet0.json", "configSet")
            bd = decode(z.read("simulink/blockDiagram.json"))["BlockDiagram"]
            require(bd["System"] == {"Ref": "system_root"} and
                    bd["SimulationSettings"]["SimulationMode"] == "normal", "Unexpected model mode or root")
            cfg, = decode(z.read("simulink/configSetInfo.json"))["ConfigSetInfo"]
            require(cfg["Active"] is True and cfg["PartName"] == "/simulink/configSet0.json", "Inactive config")
            cfg = decode(z.read("simulink/configSet0.json"))
            parts = cfg["_properties"]["Components"]["_elements"]
            solver, = [x["_properties"] for x in parts if x["_object_class"] == "Simulink.SolverCC"]
            data, = [x["_properties"] for x in parts if x["_object_class"] == "Simulink.DataIOCC"]
        else:
            bd = xml("simulink/blockdiagram.xml")
            require(len(bd.findall('.//System[@Ref="system_root"]')) == 1, "Unsupported legacy root")
            cfg = xml("simulink/configSet0.xml")
            solver, = [params(x) for x in cfg.findall('.//Object[@ClassName="Simulink.SolverCC"]')]
            data, = [params(x) for x in cfg.findall('.//Object[@ClassName="Simulink.DataIOCC"]')]
        require(solver.get("SolverName", solver.get("Solver")) == "FixedStepDiscrete"
                and float(solver["FixedStep"]) == h and float(solver["StartTime"]) == 0
                and float(solver["StopTime"]) == .9 and data["TimeSaveName"] == "tgrid",
                "SLX solver or timing mismatch")
        n, count = verify_graph(xml("simulink/systems/system_root.xml"), graph(h, closed, r))
    return dict(format="json+xml" if modern else "xml", sha256=digest(raw), blocks=n, connections=count,
                solver="FixedStepDiscrete", step_ms=h*1000, case=case, m_per_rad=r)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("sw", type=Path)
    p.add_argument("root", type=Path)
    a = p.parse_args()
    sw = read(a.sw)
    print(json.dumps([inspect_slx(read(a.root/c/"mrScrewServo.slx"), sw, c) for c in CASES], indent=2))
