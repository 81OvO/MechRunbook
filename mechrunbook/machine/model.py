"""Physical instance ledger at zero joint displacement in one named datum."""
from math import fsum, isfinite

from .expressions import number


UNITS = dict(length="mm", angle="deg", mass="kg", time="s", force="N")
IDENTITY = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def _sum_inertia(instances, centroid):
    """Parallel-axis theorem in the datum basis, retaining products of inertia."""
    def shift(item, i, j):
        offsets = [(x-y)*1e-3 for x, y in zip(item["centroid_mm"], centroid)]
        coeff = fsum(x*x for x in offsets) if i == j else 0.
        return item["inertia_kg_m2"][i][j] + item["mass_kg"]*(coeff-offsets[i]*offsets[j])

    return [[fsum(shift(row, i, j) for row in instances) for j in range(3)] for i in range(3)]


def _measure(body, pose, density):
    from ..assembly.collision import place
    from ..solid import kernel as k
    from ..solid.spec import require
    obj = place(body, pose)
    info = k.metrics(obj)
    # Integrate about a nearby reference, especially for eccentric installations.
    props = k.GProp_GProps(k.gp_Pnt(*info["centroid_mm"]))
    k.BRepGProp.VolumeProperties_s(obj, props, 1e-10, True)
    matrix = props.MatrixOfInertia()
    inertia = [[matrix.Value(i+1, j+1)*density*1e-15 for j in range(3)] for i in range(3)]
    require(all(isfinite(x) for row in inertia for x in row)
            and all(inertia[i][i] > 0 for i in range(3)), "invalid central inertia")
    return dict(info, density_kg_m3=density, mass_kg=info["volume_mm3"]*density*1e-9,
                xyz_mm=pose[0], basis=pose[1], inertia_kg_m2=inertia)


def model(data):
    """Rebuild each solid once, place all occurrences and integrate mass properties."""
    from .. import solid
    from ..assembly.motion import _basis, _poses, _tree, _vector
    from ..solid.spec import fields, identifier, require
    from .graph import digest
    fields(data, {"revision", "units", "frame", "parts", "nodes"}, {"world_pose"})
    identifier(data["frame"])
    revision = data["revision"]
    require(type(revision) is str and 0 < len(revision) <= 64 and revision.strip() == revision
            and revision.isprintable(), "expected a revision identifier")
    require(data["units"] == UNITS, "model units must be mm, deg, kg, s, N")
    require(data["frame"] == "world" or "world_pose" in data,
            "a named datum requires its explicit world_pose")
    frame = data.get("world_pose", dict(xyz_mm=[0, 0, 0], basis=IDENTITY))
    fields(frame, {"xyz_mm", "basis"})
    pose = dict(xyz_mm=_vector(frame["xyz_mm"]), basis=_basis(frame["basis"]))
    require(data["frame"] != "world" or pose == dict(xyz_mm=[0, 0, 0], basis=IDENTITY),
            "world datum must be identity")
    parts, tree = data["parts"], _tree(data["nodes"])
    require(type(parts) is dict and parts.keys() == {n["part"] for n in tree.values()},
            "parts must match referenced part IDs")
    for ids in (parts, tree):
        require(len({key.casefold() for key in ids}) == len(ids), "case-ambiguous identifiers")
    shapes = {}
    for key, item in sorted(parts.items()):
        fields(item, {"solid", "density_kg_m3"})
        require(0 < number(item["density_kg_m3"]) <= 1e7, "invalid density for "+key)
        shapes[key] = solid.shape(item["solid"])
    poses = _poses(tree, {})
    instances = {}
    for name, node in tree.items():
        key = node["part"]
        measured = _measure(shapes[key], poses[name], parts[key]["density_kg_m3"])
        instances[name] = dict(measured, part=key, geometry_sha256=digest(parts[key]["solid"]))
    total = fsum(row["mass_kg"] for row in instances.values())
    centroid = [fsum(row["mass_kg"]*row["centroid_mm"][i] for row in instances.values())/total
                for i in range(3)]
    return dict(data, world_pose=pose, status="PASS", model_sha256=digest(data), instances=instances,
                mass_kg=total, centroid_mm=centroid,
                inertia_kg_m2=_sum_inertia(instances.values(), centroid))
