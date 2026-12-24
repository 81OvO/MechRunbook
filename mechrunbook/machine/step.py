"""Millimetre AP214 faceted solids for the assembly review pose."""
import math
import re

from .geometry import cross, sub


def _real(value):
    if not math.isfinite(value):
        raise ValueError("nonfinite coordinate")
    m, e, power = format(value, ".17G").partition("E")
    return m + ("" if "." in m else ".") + e + power


def _direction(v):
    length = math.hypot(*v)
    if not length:
        raise ValueError("degenerate STEP face")
    return tuple(x/length for x in v)


def step(meshes):
    """Use the two equal, convex rings from geometry_export._mesh, in world coordinates."""
    name, rev = "Assembly", "1"
    data = []

    def entity(body):
        ref = "#"+str(len(data)+1)
        data.append(ref+"="+body+";")
        return ref

    def point(coords):
        return entity("CARTESIAN_POINT('',("+",".join(_real(v) for v in coords)+"))")

    def direction(v):
        return entity("DIRECTION('',("+",".join(_real(a) for a in v)+"))")

    def frame(origin, normal, tangent):
        return entity(f"AXIS2_PLACEMENT_3D('',{origin},{direction(normal)},{direction(tangent)})")

    app = entity("APPLICATION_CONTEXT('automotive design')")
    entity(f"APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,{app})")
    context = entity(f"PRODUCT_CONTEXT('',{app},'mechanical')")
    product = entity(f"PRODUCT('{name}','{name}','Design review',({context}))")
    version = entity(f"PRODUCT_DEFINITION_FORMATION('{rev}','',{product})")
    scope = entity(f"PRODUCT_DEFINITION_CONTEXT('part definition',{app},'design')")
    part = entity(f"PRODUCT_DEFINITION('design','',{version},{scope})")
    definition = entity(f"PRODUCT_DEFINITION_SHAPE('','',{part})")
    mm = entity("(LENGTH_UNIT()NAMED_UNIT(*)SI_UNIT(.MILLI.,.METRE.))")
    rad = entity("(NAMED_UNIT(*)PLANE_ANGLE_UNIT()SI_UNIT($,.RADIAN.))")
    sr = entity("(NAMED_UNIT(*)SI_UNIT($,.STERADIAN.)SOLID_ANGLE_UNIT())")
    tol = entity(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-6),{mm},'distance_accuracy_value','')")
    units = entity("(GEOMETRIC_REPRESENTATION_CONTEXT(3)"
                   f"GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT(({tol}))GLOBAL_UNIT_ASSIGNED_CONTEXT(({mm},{rad},{sr}))"
                   "REPRESENTATION_CONTEXT('Model','3D'))")
    items = [frame(point((0, 0, 0)), (0, 0, 1), (1, 0, 0))]
    for label, (vertices, _) in meshes.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", label):
            raise ValueError("invalid STEP instance name")
        n = len(vertices)//2
        if n < 3 or 2*n != len(vertices):
            raise ValueError("invalid extrusion")
        points = [point(v) for v in vertices]
        faces = []
        loops = [list(reversed(range(n))), list(range(n, 2*n))]
        for i in range(n):
            j = (i+1) % n
            loops.append([i, j, j+n, i+n])
        for loop in loops:
            path = entity("POLY_LOOP('',("+",".join(points[i] for i in loop)+"))")
            bound = entity(f"FACE_OUTER_BOUND('',{path},.T.)")
            p, q, r = (vertices[loop[i]] for i in (0, 1, -1))
            tangent = _direction(sub(q, p))
            normal = _direction(cross(tangent, sub(r, p)))
            basis = frame(points[loop[0]], normal, tangent)
            plane = entity(f"PLANE('',{basis})")
            faces.append(entity(f"FACE_SURFACE('',({bound}),{plane},.T.)"))
        shell = entity("CLOSED_SHELL('',("+",".join(faces)+"))")
        items.append(entity(f"FACETED_BREP('{label}',{shell})"))
    shape = entity("FACETED_BREP_SHAPE_REPRESENTATION('',("+",".join(items)+f"),{units})")
    entity(f"SHAPE_DEFINITION_REPRESENTATION({definition},{shape})")
    # A constant header epoch keeps replays byte-identical. It is not the production date.
    return ("\n".join(["ISO-10303-21;","HEADER;","FILE_DESCRIPTION(('Design review only'),'2;1');",
                       f"FILE_NAME('{name}.step','1970-01-01T00:00:00',(''),(''),'MechRunbook','MechRunbook','');",
                       "FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));","ENDSEC;","DATA;",*data,"ENDSEC;","END-ISO-10303-21;",""])).encode("ascii")
