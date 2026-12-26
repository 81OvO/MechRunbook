"""Conforming linear tetrahedra in world mm. Optional CAD meshing runs in isolation."""

from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


def _fields(obj, required, optional=()):
    if type(obj) is not dict or not required <= obj.keys() <= required.union(optional):
        raise ValueError(f"expected fields {sorted(required)}, optional {sorted(optional)}")


def _number(value, name, lo=-1e8, hi=1e8):
    if type(value) not in (int, float) or not lo <= value <= hi:
        raise ValueError(f"{name} must be a number in [{lo}, {hi}]")
    return float(value)


def _vector(value, name, n=3, lo=-1e8, hi=1e8):
    import numpy as np

    if type(value) is not list or len(value) != n:
        raise ValueError(f"expected {name} with {n} coordinates")
    return np.array([_number(v, name, lo, hi) for v in value])


def _axis(value):
    if value not in ("x", "y", "z"):
        raise ValueError("axis must be x, y or z")
    return "xyz".index(value)


def _box(geometry):
    hole = {"hole_xy_mm", "radius_mm"} if geometry["kind"] == "holed_box" else set()
    _fields(geometry, {"kind", "origin_mm", "size_mm"} | hole)
    origin = _vector(geometry["origin_mm"], "origin_mm")
    size = _vector(geometry["size_mm"], "size_mm", lo=1e-4, hi=1e6)
    if hole:
        xy = _vector(geometry["hole_xy_mm"], "hole_xy_mm", 2)
        radius = _number(geometry["radius_mm"], "radius_mm", 1e-4, 1e6)
        if ((xy-origin[:2] <= radius) | (origin[:2]+size[:2]-xy <= radius)).any():
            raise ValueError("the Z bore must be strictly inside the XY rectangle")
    return origin, size


def _budget(nodes, elements):
    if not 4 <= nodes <= 12000 or not 1 <= elements <= 60000:
        raise ValueError("expected 4..12000 nodes and 1..60000 TET4 elements")


def _properties(volume, center, inertia):
    """Unit-density inertia about the centroid in world axes, in mm^5."""
    import numpy as np

    center = np.asarray(center, dtype=float)
    inertia = np.asarray(inertia, dtype=float)
    if (center.shape != (3,) or inertia.shape != (3, 3) or not 0 < volume < math.inf
            or not np.isfinite(center).all() or not np.isfinite(inertia).all()
            or abs(inertia-inertia.T).max() > 1e-10*abs(inertia).max()):
        raise ValueError("invalid geometric properties or asymmetric centroidal inertia")
    inertia = (inertia+inertia.T)/2
    principal = np.linalg.eigvalsh(inertia)
    if principal[0] <= 0 or principal[2] > (principal[0]+principal[1])*(1+1e-10):
        raise ValueError("nonphysical principal inertia of the solid")
    return dict(volume_mm3=float(volume), centroid_mm=center.tolist(), inertia_mm5=inertia.tolist())


def _tet_properties(corners, volumes):
    """Exact first and second volume moments of the supplied linear tets."""
    import numpy as np

    # Accumulate in local coordinates to avoid subtracting large origin moments.
    origin = corners[0, 0]
    q = corners-origin
    volume = volumes.sum()
    center = (volumes @ q.mean(axis=1))/volume
    q -= center
    # Integral of N_i N_j is V (1 + delta_ij) / 20.
    second = np.einsum("e,eia,eib->ab", volumes/20, q, q+q.sum(axis=1, keepdims=True))
    inertia = -second
    xx, yy, zz = second.diagonal()
    np.fill_diagonal(inertia, (yy+zz, xx+zz, xx+yy))
    return _properties(volume, origin+center, inertia)


def _explicit_topology(tets, corners):
    """Check exterior vertex fans and positive-volume overlap in supplied meshes."""
    import numpy as np
    from .elements import _faces

    # At each boundary vertex the oriented incident faces must form one
    # cycle. Edge and point pinches would create fictitious connections.
    fans = {}
    for a, b, c in _faces(tets).tolist():
        for i, j, k in ((a, b, c), (b, c, a), (c, a, b)):
            fan = fans.setdefault(i, {})
            if j in fan:
                raise ValueError("nonmanifold exterior edge")
            fan[j] = k
    for fan in fans.values():
        start = end = next(iter(fan))
        while end in fan:
            end = fan.pop(end)
        if fan or end != start:
            raise ValueError("nonmanifold exterior vertex")

    # Sweep the box endpoints before applying the full separating-axis
    # test. Bound the work even for adversarially overlapping boxes.
    lo, hi = corners.min(axis=1), corners.max(axis=1)
    axis = np.argmax(np.ptp(lo, axis=0)/(hi-lo).mean(axis=0))
    order = np.argsort(lo[:, axis])
    lo, hi = lo[order], hi[order]
    stops = np.searchsorted(lo[:, axis], hi[:, axis])
    if (stops-np.arange(len(tets))).sum() > 50000000:
        raise ValueError("explicit mesh exceeds overlap sweep budget")
    pairs = []
    for i, stop in enumerate(stops):
        s = slice(i+1, stop)
        valid = ((hi[s] > lo[i]) & (lo[s] < hi[i])).all(axis=1)
        pairs.extend((i, j) for j in i+1+np.flatnonzero(valid))
        if len(pairs) > 300000:
            raise ValueError("explicit mesh exceeds overlap test budget")
    edges = corners[:, [1, 2, 3, 2, 3, 3]]-corners[:, [0, 0, 0, 1, 1, 2]]
    normals = np.cross(edges[:, [0, 0, 1, 3]], edges[:, [1, 2, 2, 4]])
    for start in range(0, len(pairs), 1024):
        i, j = order[np.array(pairs[start:start+1024])].T
        cross = np.cross(edges[i, :, None], edges[j, None, :]).reshape(-1, 36, 3)
        axes = np.concatenate([normals[i], normals[j], cross], axis=1)
        lengths = np.linalg.norm(axes, axis=2)
        first = corners[i]-corners[i, :1]
        second = corners[j]-corners[i, :1]
        a = np.einsum("bik,bjk->bij", axes, first)
        b = np.einsum("bik,bjk->bij", axes, second)
        gap = np.maximum(a.min(axis=2)-b.max(axis=2), b.min(axis=2)-a.max(axis=2))
        scale = np.maximum(abs(first).max(axis=(1, 2)), abs(second).max(axis=(1, 2)))
        separate = (lengths > 0) & (gap >= -1e-12*lengths*scale[:, None])
        if not separate.any(axis=1).all():
            raise ValueError("overlapping explicit tetrahedra")


def _structured(geometry, mesh):
    import numpy as np

    origin, size = _box(geometry)
    _fields(mesh, {"divisions"}, {"refine"})
    counts = mesh["divisions"]
    if (type(counts) is not list or len(counts) != 3
            or any(type(n) is not int or not 1 <= n <= 12000 for n in counts)):
        raise ValueError("expected three positive integer divisions")
    _budget(math.prod(n+1 for n in counts), 6*math.prod(counts))
    axes = [np.linspace(a, a+s, n+1) for a, s, n in zip(origin, size, counts)]
    refinement = None
    if "refine" in mesh:
        opt = mesh["refine"]
        _fields(opt, {"axis", "range_mm", "factor"})
        i = _axis(opt["axis"])
        lo, hi = _vector(opt["range_mm"], "range_mm", 2)
        factor = opt["factor"]
        a = axes[i]
        if not a[0] <= lo < hi <= a[-1] or type(factor) is not int or not 2 <= factor <= 64:
            raise ValueError("refine a nonempty in-box interval by an integer factor 2..64")
        # Refine complete intersected slabs so no hanging nodes appear.
        tol = 8*np.spacing(max(abs(a[0]), abs(a[-1])))
        hit = (a[:-1] < hi-tol) & (a[1:] > lo+tol)
        if not hit.any():
            raise ValueError("unresolved refinement interval")
        new = counts.copy()
        new[i] += (factor-1)*int(hit.sum())
        _budget(math.prod(n+1 for n in new), 6*math.prod(new))
        extra = a[:-1][hit, None] + np.diff(a)[hit, None]*(np.arange(1, factor)/factor)
        axes[i] = np.sort(np.concatenate((a, extra.ravel())))
        refinement = dict(axis=opt["axis"], factor=factor, slabs=int(hit.sum()),
                          range_mm=[float(a[:-1][hit][0]), float(a[1:][hit][-1])],
                          spacing_mm=float(size[i]/counts[i]/factor))
    shape = tuple(map(len, axes))
    nodes = np.stack(np.meshgrid(*axes, indexing="ij"), axis=-1).reshape(-1, 3)
    base = np.arange(len(nodes)).reshape(shape)[:-1, :-1, :-1]
    # The same cube diagonal and face diagonals in every cell. Orient each
    # of the six monotone corner paths for a positive Jacobian.
    x, y, z = shape[1]*shape[2], shape[2], 1
    end = x+y+z
    offsets = np.array([[0, x, x+y, end], [0, x+z, x, end],
                        [0, y, y+z, end], [0, x+y, y, end],
                        [0, z, x+z, end], [0, y+z, z, end]])
    tets = (base.reshape(-1, 1, 1)+offsets).reshape(-1, 4)
    volume = float(size.prod())
    a, b, c = size**2
    inertia = np.diag([b+c, a+c, a+b])*(volume/12)
    return nodes, tets, dict(method="box_6tet", cad_volume_mm3=volume,
                             geometry_properties=_properties(volume, origin+size/2, inertia),
                             divisions=[n-1 for n in shape], refinement=refinement)


_SI_POWERS = dict(zip(
    b".EXA. .PETA. .TERA. .GIGA. .MEGA. .KILO. .HECTO. .DECA. $ .DECI. .CENTI. "
    b".MILLI. .MICRO. .NANO. .PICO. .FEMTO. .ATTO.".split(),
    (18, 15, 12, 9, 6, 3, 2, 1, 0, -1, -2, -3, -6, -9, -12, -15, -18), strict=True))


def _step_length_mm(tag, units, *, direct=False):
    """Resolve one length or a positive conversion from a direct SI length."""
    body = units.get(tag, b"")
    si = re.fullmatch(rb"\(LENGTH_UNIT\(\)NAMED_UNIT\(\*\)SI_UNIT\(([^,]+),\.METRE\.\)\)", body)
    if si and si[1] in _SI_POWERS:
        return 10.**(_SI_POWERS[si[1]]+3)
    conversion = re.fullmatch(
        rb"\(CONVERSION_BASED_UNIT\(@,#([0-9]+)\)LENGTH_UNIT\(\)NAMED_UNIT\((\*|#[0-9]+)\)\)", body)
    if direct or not conversion:
        raise ValueError("invalid or ambiguous STEP length unit")
    if conversion[2] != b"*":
        dimensions = units.get(conversion[2][1:].lstrip(b"0"), b"")
        values = re.fullmatch(rb"DIMENSIONAL_EXPONENTS\(([^)]+)\)", dimensions)
        if not values or list(map(float, values[1].split(b","))) != [1, 0, 0, 0, 0, 0, 0]:
            raise ValueError("invalid STEP length dimensions")
    measure = units.get(conversion[1].lstrip(b"0"), b"")
    factor = re.fullmatch(
        rb"(?:LENGTH_)?MEASURE_WITH_UNIT\((?:POSITIVE_)?LENGTH_MEASURE\("
        rb"([+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:E[+-]?[0-9]+)?)\),#([0-9]+)\)", measure)
    if not factor:
        raise ValueError("expected STEP length conversion measure and SI reference")
    scale = float(factor[1])*_step_length_mm(factor[2].lstrip(b"0"), units, direct=True)
    if not 0 < scale < math.inf:
        raise ValueError("expected positive finite STEP length conversion")
    return scale


def _step_context_mm(body, units):
    # Preserve duplicate references. A set would hide duplicate length entries.
    contexts = re.findall(rb"\bGLOBAL_UNIT_ASSIGNED_CONTEXT\(\(([^()]*)\)\)", body)
    if (body.count(b"GLOBAL_UNIT_ASSIGNED_CONTEXT(") != 1 or len(contexts) != 1
            or not re.fullmatch(rb"#[0-9]+(?:,#[0-9]+)*", contexts[0])):
        raise ValueError("expected one STEP unit list in each 3D geometry context")
    lengths = []
    for entry in contexts[0].split(b","):
        tag = entry[1:].lstrip(b"0")
        unit = units.get(tag, b"")
        if b"NAMED_UNIT(" not in unit:
            raise ValueError("invalid reference in STEP unit context")
        if re.search(rb"\bLENGTH_UNIT\(", unit) or b".METRE." in unit:
            lengths.append(_step_length_mm(tag, units))
    if len(lengths) != 1:
        raise ValueError("expected exactly one STEP length unit in each 3D geometry context")
    return lengths[0]


def _step_references(data):
    """Guard against tolerant readers silently dropping missing references.

    Limited to self-contained Part 21 data. This is not schema validation.
    The importer handles only one common length scale across 3D contexts.
    """
    text = re.sub(rb"/\*.*?\*/|'(?:[^']++|'')*+'",
                  lambda m: b"@" if m[0].startswith(b"'") else b" ", data, flags=re.S)
    end = b"END-ISO-10303-21;"
    if (not text.strip().startswith(b"ISO-10303-21;") or not text.strip().endswith(end)
            or text.count(end) != 1 or b"'" in text or b"/*" in text):
        raise ValueError("expected one complete Part 21 STEP file")
    ids, refs, units, contexts, shapes = set(), set(), {}, {}, set()
    for match in re.finditer(rb"#([0-9]+)\s*=\s*([^;]*);", text):
        tag = match[1].lstrip(b"0")
        if tag in ids:
            raise ValueError("duplicate STEP entity number")
        ids.add(tag)
        body = match[2]
        targets = {n.lstrip(b"0") for n in re.findall(rb"#([0-9]+)", body)}
        refs.update(targets)
        if len(ids) > 500000 or len(refs) > 500000:
            raise ValueError("STEP entity budget exceeded")
        if b"UNIT" in body or b"DIMENSIONAL_EXPONENTS" in body:
            units[tag] = b"".join(body.split())
        if re.search(rb"\bGEOMETRIC_REPRESENTATION_CONTEXT\s*\(", body):
            compact = b"".join(body.split())
            dims = re.findall(rb"\bGEOMETRIC_REPRESENTATION_CONTEXT\(([0-9]+)\)", compact)
            if len(dims) != 1 or dims[0].lstrip(b"0") not in (b"1", b"2", b"3"):
                raise ValueError("invalid STEP geometry context dimension")
            if dims[0].lstrip(b"0") == b"3":
                contexts[tag] = compact
        # Bind the shape's actual context argument. References in uncertainty
        # records, strings, metadata or other shapes cannot supply its units.
        if b"SHAPE_REPRESENTATION" in body and re.search(rb"\b[A-Z0-9_]*SHAPE_REPRESENTATION\s*\(", body):
            shape = re.search(rb"\b(?:[A-Z0-9_]*SHAPE_)?REPRESENTATION\([@$],"
                              rb"\([#0-9,]*\),#([0-9]+)\)", b"".join(body.split()))
            if not shape:
                raise ValueError("missing or invalid STEP shape context argument")
            shapes.add(shape[1].lstrip(b"0"))
    if refs-ids:
        raise ValueError("unresolved STEP entity reference")
    if not shapes or not shapes <= contexts.keys():
        raise ValueError("expected a 3D STEP geometry context for each shape representation")
    scales = [_step_context_mm(body, units) for body in contexts.values()]
    if not all(math.isclose(s, scales[0], rel_tol=1e-12) for s in scales):
        raise ValueError("mixed length scales across STEP 3D contexts")
    return scales[0]


def _gmsh_mesh(geometry, mesh):
    """Native working state and filenames are private to the child process."""
    import gmsh
    import numpy as np

    gmsh.initialize([], readConfigFiles=False, interruptible=False)
    try:
        option, model = gmsh.option, gmsh.model
        occ, mesher = model.occ, model.mesh
        option.setNumber("General.Terminal", 0)
        option.setNumber("General.SaveSession", 0)
        option.setNumber("General.NumThreads", 1)
        option.setNumber("Geometry.OCCImportLabels", 0)
        option.setString("Geometry.OCCTargetUnit", "MM")
        source = {}
        if geometry["kind"] == "step":
            source["step_length_unit_mm"] = _step_references(Path("model.step").read_bytes())
            occ.importShapes("model.step", highestDimOnly=False, format="step")
        else:
            a, size = geometry["origin_mm"], geometry["size_mm"]
            block = occ.addBox(*a, *size)
            bore = occ.addCylinder(*geometry["hole_xy_mm"], a[2]-size[2],
                                   0, 0, 3*size[2], geometry["radius_mm"])
            occ.cut([(3, block)], [(3, bore)])
        occ.synchronize()
        volumes = model.getEntities(3)
        if len(volumes) != 1 or len(model.getEntities()) > 5000:
            raise ValueError("expected a single solid with at most 5000 entities")
        group = volumes
        for dim in (2, 1, 0):
            group = list(set(model.getBoundary(group, combined=False, oriented=False)))
            if set(group) != set(model.getEntities(dim)):
                raise ValueError("loose geometry outside the STEP solid")
        volume = occ.getMass(*volumes[0])
        bounds = np.array(occ.getBoundingBox(*volumes[0])).reshape(2, 3)
        if not (0 < volume <= 1e18 and (np.abs(bounds) <= 1.1e8).all()):
            raise ValueError("unsupported CAD volume or bounds")
        h = mesh["size_mm"]
        local = mesh.get("refine")
        # Preflight feature, boundary and bulk density before native generation.
        area = sum(occ.getMass(*face) for face in model.getEntities(2))
        length = sum(occ.getMass(*edge) for edge in model.getEntities(1))
        if (volume/h**3 > 11000 or area/h**2 > 24000 or length/h > 24000
                or (bounds[1]-bounds[0]).max()/h > 6000):
            raise ValueError("requested mesh exceeds the preflight budget")
        smallest = h
        if local:
            p, r, small = local["center_mm"], local["radius_mm"], local["size_mm"]
            if (np.linalg.norm(np.clip(p, *bounds)-p) >= r
                    or min(volume, 4*math.pi*r**3/3)/small**3 > 11000):
                raise ValueError("refinement ball outside CAD bounds or too dense")
            field = mesher.field.add("Ball")
            for key, value in zip(("XCenter", "YCenter", "ZCenter", "Radius", "VIn", "VOut"),
                                  [*p, r, small, h]):
                mesher.field.setNumber(field, key, value)
            mesher.field.setAsBackgroundMesh(field)
            smallest = small
        for key, value in (("MeshSizeMax", h), ("MeshSizeMin", smallest),
                           ("MeshSizeExtendFromBoundary", 0), ("MeshSizeFromPoints", 0),
                           ("MeshSizeFromCurvature", 0), ("MinimumCirclePoints", 16),
                           ("ElementOrder", 1), ("Algorithm3D", 1), ("Optimize", 1),
                           ("RandomSeed", 1), ("Reproducible", 1)):
            option.setNumber("Mesh."+key, value)
        mesher.generate(3)
        tags, xyz, _ = mesher.getNodes()
        kinds, _, connectivity = mesher.getElements(3)
        if list(kinds) != [4]:
            raise ValueError("expected only four-node tetrahedra")
        _budget(len(tags), len(connectivity[0])//4)
        order = np.argsort(tags)
        nodes = xyz.reshape(-1, 3)[order]
        indices = np.searchsorted(tags[order], connectivity[0])
        if not np.array_equal(tags[order][indices], connectivity[0]):
            raise ValueError("Gmsh returned unknown node tags")
        np.savez("mesh.npz", nodes=nodes, tets=indices.reshape(-1, 4))
        # Query the CAD solid, independent of mesh size. OCC loses precision
        # for distant origins. Translate only a copy after saving the mesh.
        center = np.array(occ.getCenterOfMass(*volumes[0]))
        copy = occ.copy(volumes)
        occ.translate(copy, *(-center))
        inertia = np.asarray(occ.getMatrixOfInertia(*copy[0])).reshape(3, 3)
        return dict(method="gmsh_tet4", gmsh_version=gmsh.__version__,
                    geometry_properties=_properties(volume, center, inertia),
                    cad_volume_mm3=volume, refinement=None, **source)
    finally:
        gmsh.finalize()


def _native(geometry, mesh, step_bytes):
    import numpy as np

    _fields(mesh, {"size_mm"}, {"refine"})
    h = _number(mesh["size_mm"], "size_mm", 1e-4, 1e6)
    if "refine" in mesh:
        r = mesh["refine"]
        _fields(r, {"center_mm", "radius_mm", "size_mm"})
        _vector(r["center_mm"], "center_mm")
        small = _number(r["size_mm"], "refine size_mm", h/16, h)
        _number(r["radius_mm"], "radius_mm", small, 1e6)
        if small >= h:
            raise ValueError("refine size_mm must be smaller than the global size")
    if geometry["kind"] == "step":
        _fields(geometry, {"kind", "sha256"})
        if (type(step_bytes) is not bytes or len(step_bytes) > 64*1024*1024
                or sha256(step_bytes).hexdigest() != geometry["sha256"]):
            raise ValueError("expected STEP bytes up to 64 MiB with the declared sha256")
    else:
        _box(geometry)
    # -I -S also works with the isolated PowerShell launcher. Reuse absolute
    # dependency search paths, never interpret the request as Python or a path.
    with TemporaryDirectory(prefix="fem3d-") as tmp:
        folder = Path(tmp)
        if step_bytes is not None:
            (folder/"model.step").write_bytes(step_bytes)
        paths = [p for p in sys.path if os.path.isabs(p) and os.path.isdir(p)]
        env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp, OMP_NUM_THREADS="1",
                   OPENBLAS_NUM_THREADS="1")
        try:
            proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(Path(__file__).resolve()),
                                   "--gmsh-worker"], cwd=tmp, env=env, timeout=60,
                                  input=json.dumps([paths, geometry, mesh]).encode(),
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Gmsh exceeded 60 s") from exc
        if proc.returncode or not (folder/"result.json").is_file():
            raise ValueError("native Gmsh process failed")
        info = json.loads((folder/"result.json").read_text(encoding="utf-8"))
        if "error" in info:
            raise ValueError(info["error"])
        with np.load(folder/"mesh.npz", allow_pickle=False) as data:
            return data["nodes"], data["tets"], info


def generate(geometry, mesh, step_bytes=None):
    """Return coordinates, positive zero-based TET4 and measured quality."""
    import numpy as np
    from .elements import _geometry, array

    kind = geometry.get("kind") if type(geometry) is dict else None
    if kind != "step" and step_bytes is not None:
        raise ValueError("STEP data only applies to step geometry")
    if kind == "box":
        nodes, tets, info = _structured(geometry, mesh)
    elif kind in ("holed_box", "step"):
        nodes, tets, info = _native(geometry, mesh, step_bytes)
    elif kind == "tet4":
        _fields(geometry, {"kind", "nodes_mm", "tets"})
        _fields(mesh, set())
        if type(geometry["nodes_mm"]) is not list or type(geometry["tets"]) is not list:
            raise ValueError("expected lists of nodes and TET4")
        _budget(len(geometry["nodes_mm"]), len(geometry["tets"]))
        nodes = array(geometry["nodes_mm"], "nodes_mm")
        tets = array(geometry["tets"], "tets", "iu")
        info = dict(method="explicit_tet4", refinement=None)
    else:
        raise ValueError("geometry kind must be box, holed_box, step or tet4")
    volumes, quality, _ = _geometry(nodes, tets)
    if np.abs(nodes).max() > 1.1e8 or len(np.unique(nodes, axis=0)) != len(nodes):
        raise ValueError("duplicate coordinates or excessive node magnitude")
    corners = nodes[tets]
    if kind == "tet4":
        _explicit_topology(tets, corners)
        info["geometry_properties"] = _tet_properties(corners, volumes)
    edges = corners[:, [1, 2, 3, 2, 3, 3]]-corners[:, [0, 0, 0, 1, 1, 2]]
    lengths = np.linalg.norm(edges, axis=2)
    info.update(nodes=len(nodes), elements=len(tets), volume_mm3=float(volumes.sum()),
                min_volume_mm3=float(volumes.min()), min_mean_ratio=float(quality.min()),
                max_edge_mm=float(lengths.max()),
                bounds_mm=[nodes.min(axis=0).tolist(), nodes.max(axis=0).tolist()])
    if "cad_volume_mm3" in info:
        info["volume_error_fraction"] = abs(info["volume_mm3"]/info["cad_volume_mm3"]-1)
    if kind in ("holed_box", "step") and "refine" in mesh:
        opt = mesh["refine"]
        dist = np.linalg.norm(corners.mean(axis=1)-opt["center_mm"], axis=1)
        hit = dist <= opt["radius_mm"]
        if not hit.any():
            raise ValueError("no element centroids in requested refinement ball")
        info["refinement"] = dict(elements=int(hit.sum()), size_mm=opt["size_mm"],
                                  mean_edge_mm=float(lengths[hit].mean()),
                                  outside_mean_edge_mm=float(lengths[~hit].mean()) if not hit.all() else None)
    return nodes, tets, info


if __name__ == "__main__" and sys.argv[1:] == ["--gmsh-worker"]:
    paths, geometry, mesh = json.load(sys.stdin.buffer)
    sys.path.extend(paths)
    try:
        result = _gmsh_mesh(geometry, mesh)
    except (ImportError, OSError):
        result = {"error": "STEP and holed_box require optional Gmsh and NumPy"}
    except ValueError as exc:
        result = {"error": str(exc)}
    except Exception:
        result = {"error": "Gmsh could not import or tetrahedralize the solid"}
    Path("result.json").write_text(json.dumps(result, allow_nan=False), encoding="utf-8")
