"""Construct one valid OCCT solid at each step. Imported only for geometry work."""
from math import isclose

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepExtrema import BRepExtrema_IsInFace, BRepExtrema_IsOnEdge
from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer
from OCP.GeomAbs import GeomAbs_Plane
from OCP.TopAbs import TopAbs_REVERSED
from OCP.TopExp import TopExp
from OCP.collections import IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as ShapeMap

from ..solid import kernel as k
from ..solid.spec import require
from .plan import PLANES


def _prism(row):
    index = PLANES[row["plane"]]
    axis = [0, 0, 0]
    axis[index] = 1
    offset = row["offset"]-row["reverse"]
    height = row["forward"]+row["reverse"]
    profile = row["profile"]
    if profile["kind"] == "circle":
        origin = list(profile["center"])
        origin.insert(index, offset)
        request = dict(op="cylinder", radius=profile["radius"])
    else:
        origin = [0, 0, 0]
        origin[index] = offset
        # On XZ the second coordinate of the right-handed local frame is -Z.
        points = profile["points"]
        if index == 1:
            points = [[u, -v] for u, v in points]
        request = dict(op="extrude", x_dir=[0, 1, 0] if index == 0 else [1, 0, 0], profile=points)
    return k.one_solid(k.make(dict(request, origin=origin, axis=axis, height=height), {}))


def _pick(body, kind, point):
    """Avoid unstable topology indexes, including seam/endpoint ambiguity."""
    vertex = k.BRepBuilderAPI_MakeVertex(k.gp_Pnt(*point)).Vertex()
    candidates = ShapeMap()
    TopExp.MapShapes_s(body, kind, candidates)
    matches = []
    for i in range(1, candidates.Extent()+1):
        item = candidates.FindKey(i)
        probe = k.BRepExtrema_DistShapeShape(vertex, item)
        require(probe.IsDone(), "projection failed")
        if probe.Value() <= 1e-6:
            matches.append((item, probe.SupportTypeShape2(1)))
    require(len(matches) == 1, f"point {point} matched {len(matches)} entities, expected one")
    item, support = matches[0]
    if kind == k.TopAbs_EDGE:
        require(support == BRepExtrema_IsOnEdge, "pick an edge interior away from vertices")
        return k.TopoDS.Edge(item)
    require(support == BRepExtrema_IsInFace, "to_face must pick a face interior")
    return k.TopoDS.Face(item)


def _contact_area(face, tool):
    hit = k.BRepAlgoAPI_Common(face, tool)
    require(hit.IsDone(), "cannot intersect extrusion and face")
    props = k.GProp_GProps()
    k.BRepGProp.SurfaceProperties_s(hit.Shape(), props)
    return props.Mass()


def _check_target(body, row, point, tool):
    face = _pick(body, k.TopAbs_FACE, point)
    surface = BRepAdaptor_Surface(face)
    require(surface.GetType() == GeomAbs_Plane, "to_face must select a plane")
    plane = surface.Plane()
    index = PLANES[row["plane"]]
    normal = plane.Axis().Direction().Coord()
    require(all(abs(n) < 1e-12 for i, n in enumerate(normal) if i != index),
            "to_face must be parallel to the sketch")
    require(abs(plane.Location().Coord()[index]-point[index]) <= 1e-8,
            "to_face point does not lie on the requested stop plane")
    require(_contact_area(face, tool) > 1e-10, "extrusion misses the selected stop face")


def _check_entrance(body, row, tool, volume):
    # A full-volume cut inside solid stock could be a sealed void. Require the
    # entire circle (or counterbore annulus) to open on an actual starting face.
    axis = PLANES[row["plane"]]
    direction = 1 if row["forward"] else -1
    area = 0.
    for item in k.subshapes(body, k.TopAbs_FACE):
        face = k.TopoDS.Face(item)
        surface = BRepAdaptor_Surface(face)
        if surface.GetType() != GeomAbs_Plane:
            continue
        plane = surface.Plane()
        normal = plane.Axis().Direction().Coord()
        side = -1 if face.Orientation() == TopAbs_REVERSED else 1
        if (all(abs(n) < 1e-12 for i, n in enumerate(normal) if i != axis)
                and normal[axis]*side*direction < 0
                and abs(plane.Location().Coord()[axis]-row["offset"]) <= 1e-8):
            area += _contact_area(face, tool)
    require(isclose(area, volume/(row["forward"]+row["reverse"]), rel_tol=1e-7, abs_tol=1e-10),
            "incomplete hole or counterbore entrance on the specified face")


def _finish(body, row):
    builder = (k.BRepFilletAPI_MakeFillet if row["op"] == "fillet" else BRepFilletAPI_MakeChamfer)(body)
    for point in row["points"]:
        edge = _pick(body, k.TopAbs_EDGE, point)
        adjacent = sum(any(item.IsSame(edge) for item in k.subshapes(face, k.TopAbs_EDGE))
                       for face in k.subshapes(body, k.TopAbs_FACE))
        require(adjacent == 2, "a seam or degenerate boundary cannot seed an edge treatment")
        require(builder.Contour(edge) == 0, "duplicate edge or tangent contour")
        builder.Add(row["size"], edge)
        require(builder.Contour(edge) > 0, "edge is not a blend contour")
    builder.Build()
    require(builder.IsDone(), "edge treatment failed, check size and contour")
    return k.one_solid(builder.Shape())


def _step(body, row, check, support):
    if row["op"] in ("fillet", "chamfer"):
        return _finish(body, row)
    tool = _prism(row)
    if "removal_mm3" in check:
        _check_entrance(body, row, tool, check["removal_mm3"])
    if "face_point" in check:
        require(support is not None, "to_face needs an earlier body")
        _check_target(support, row, check["face_point"], tool)
    if body is None:
        return tool
    operation = (k.BRepAlgoAPI_Cut if row["op"] == "cut" else k.BRepAlgoAPI_Fuse)(body, tool)
    require(operation.IsDone(), "boolean failed")
    operation.SimplifyResult()
    return k.one_solid(operation.Shape())


def construct(plan):
    body, previous = None, 0.
    history, operations = [], []
    starts = {f["operations"][0] for f in plan["features"] if f["operations"]}
    for row in plan["operations"]:
        key = row["id"]
        try:
            # A seed can cut away its own reference point. Every copy targets
            # the same face on the input body of the entire design feature.
            if key in starts:
                support = body
            check = plan["checks"].get(key, {})
            body = _step(body, row, check, support)
            metrics = k.metrics(body)
            metrics["center_mm"] = metrics.pop("centroid_mm")
            change = metrics["volume_mm3"]-previous
            delta = {"add": change, "cut": -change}.get(row["op"], abs(change))
            require(delta > max(1e-12, previous*1e-11), "no measurable material change")
            if "removal_mm3" in check:
                require(isclose(delta, check["removal_mm3"], rel_tol=1e-7, abs_tol=1e-10),
                        "incomplete hole or counterbore, check stock, depth and placement")
            if "addition_mm3" in check:
                require(isclose(delta, check["addition_mm3"], rel_tol=1e-7, abs_tol=1e-10),
                        "shaft step overlaps existing stock")
            history.append(dict(id=key, change_mm3=change, **metrics, **check))
            operations.append(dict(row, **{field: metrics[field] for field in
                                           ("volume_mm3", "bounds_mm", "center_mm")}))
            previous = metrics["volume_mm3"]
        except Exception as exc:
            raise ValueError(f"{key} ({row['op']}): {exc}") from exc
    return body, metrics, operations, history
