"""Deterministic nominal plate, millimetre STEP with six planar faces."""
import re


def plate_step(spec):
    """Export only the approved geometry family. No tolerances or PMI in STEP."""
    name = spec["drawing"]+"-01"
    rev = spec["revision"]
    x,y,z = (spec[k] for k in ("length_mm","width_mm","thickness_mm"))
    if (spec["ribs"] is not None or any(type(n) is not int or not 1 <= n <= 3000 for n in (x,y,z))
            or not re.fullmatch("[A-Z][A-Z0-9-]{0,11}-01", name) or not re.fullmatch("[A-Z0-9]{1,3}",rev)):
        raise ValueError("expected an integral, solid, unreinforced plate")
    data = []

    def entity(body):
        ref = "#"+str(len(data)+1)
        data.append(ref+"="+body+";")
        return ref

    def point(coords):
        return entity("CARTESIAN_POINT('',("+",".join(f"{v}." for v in coords)+"))")

    def direction(v):
        return entity("DIRECTION('',("+",".join(f"{a}." for a in v)+"))")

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
    corners = [point((a,b,c)) for c in (0,z) for a,b in ((0,0),(x,0),(x,y),(0,y))]
    world = frame(corners[0], (0,0,1), (1,0,0))
    faces = []
    # Positive winding about the outward normal. Adjacent faces share Cartesian points.
    for loop, normal in (((0,3,2,1),(0,0,-1)), ((4,5,6,7),(0,0,1)),
                         ((0,1,5,4),(0,-1,0)), ((1,2,6,5),(1,0,0)),
                         ((2,3,7,6),(0,1,0)), ((3,0,4,7),(-1,0,0))):
        path = entity("POLY_LOOP('',("+",".join(corners[i] for i in loop)+"))")
        bound = entity(f"FACE_OUTER_BOUND('',{path},.T.)")
        basis = frame(corners[loop[0]],normal,(0,1,0) if normal[0] else (1,0,0))
        plane = entity(f"PLANE('',{basis})")
        faces.append(entity(f"FACE_SURFACE('',({bound}),{plane},.T.)"))
    shell = entity("CLOSED_SHELL('',("+",".join(faces)+"))")
    solid = entity(f"FACETED_BREP('{name}',{shell})")
    shape = entity(f"FACETED_BREP_SHAPE_REPRESENTATION('',({world},{solid}),{units})")
    entity(f"SHAPE_DEFINITION_REPRESENTATION({definition},{shape})")
    # A constant header epoch keeps replays byte-identical. It is not the production date.
    return ("\n".join(["ISO-10303-21;","HEADER;","FILE_DESCRIPTION(('Design review only'),'2;1');",
                       f"FILE_NAME('{name}.step','1970-01-01T00:00:00',(''),(''),'MechRunbook','MechRunbook','');",
                       "FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));","ENDSEC;","DATA;",*data,"ENDSEC;","END-ISO-10303-21;",""])).encode("ascii")
