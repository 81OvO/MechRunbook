"""Construct, position and test the actual assembly B-reps. No native host."""
from itertools import combinations
from math import isfinite
from ..driveparts import shape
from ..solid.spec import require


def _bool(k, op, a, b):
    job = k.BOOLEAN[op](a,b)
    require(job.IsDone(), "failed "+op)
    return job.Shape()


def _stock(k, spec):
    body = k.make(spec["blanks"][0], {})
    for blank in spec["blanks"][1:]:
        body = _bool(k, "fuse", body, k.make(blank, {}))
    if spec["cuts"]:
        from OCP.collections import List_TopoDS_Shape
        args, cutters = List_TopoDS_Shape(), List_TopoDS_Shape()
        args.Append(body)
        for tool in spec["cuts"]:
            cutters.Append(k.make(tool, {}))
        job = k.BRepAlgoAPI_Cut()
        job.SetRunParallel(False)
        job.SetArguments(args)
        job.SetTools(cutters)
        job.Build()
        require(job.IsDone(), "case or cover machining failed")
        body = job.Shape()
    return body


def bodies(k, plan):
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    builder, assembly = BRep_Builder(), TopoDS_Compound()
    builder.MakeCompound(assembly)
    cast, grouped, solids = None, {}, {}
    for name,part in plan["parts"].items():
        spec = part["spec"]
        try:
            if "split" in spec:
                if cast is None:
                    cast = _stock(k,spec)
                body = _bool(k, "common", cast, k.make(spec["split"],{}))
            elif spec["kind"] == "machined":
                body = _stock(k, spec)
            else:
                body = shape(spec, detail=plan["detail"])
            for cutter in part.get("drill", ()):
                body = _bool(k,"cut",body,k.make(cutter,{}))
            if part["rotation_x_deg"] or any(part["origin_mm"]):
                body = k.make(dict(op="transform", base="p", axis=[1,0,0],
                                   angle=part["rotation_x_deg"], shift=part["origin_mm"]), {"p":body})
            require(k.BRepCheck_Analyzer(body).IsValid(), "invalid topology")
            components = list(k.subshapes(body,k.TopAbs_SOLID))
            multiple = plan["detail"] == "detailed" and part["kind"] == "bearing"
            require(len(components) >= 5 if multiple else len(components) == 1, "wrong solid count")
            for i,item in enumerate(components,1):
                label = f"{name}__{i:02}" if multiple else name
                solids[label] = item
                builder.Add(assembly,item)
            grouped[name] = body
        except Exception as exc:
            raise ValueError(f"cannot assemble {name}: {exc}") from exc
    return assembly, grouped, solids


def static(k, grouped, bounds):
    """Reject disjoint boxes first, then intersect remaining instance pairs."""
    overlaps = {}
    count = tested = 0
    meshes = {}
    for a,b in combinations(grouped,2):
        count += 1
        u,v = bounds[a],bounds[b]
        gap = max(max(u[i],v[i]) - min(u[i+3],v[i+3]) for i in range(3))
        method, volume = "bounds", 0.
        if gap < -1e-8:
            tested += 1
            method = "solid_common"
            result = _bool(k, "common", grouped[a], grouped[b])
            for item in k.subshapes(result,k.TopAbs_SOLID):
                prop = k.GProp_GProps()
                k.BRepGProp.VolumeProperties_s(item, prop, 1e-9, True)
                require(isfinite(prop.Mass()), "non-finite intersection")
                volume += abs(prop.Mass())
            if volume > 1e-6:
                overlaps[a+"/"+b] = round(volume,8)
        if a.startswith("gear_") and b.startswith("gear_") and a[5] == b[5]:
            meshes[a+"/"+b] = dict(method=method, common_mm3=round(volume,8))
    return dict(home_pairs=count, separated_by_bounds=count-tested, boolean_pairs=tested,
                interference_mm3=overlaps, mesh_pairs=meshes, threshold_mm3=1e-6,
                bounds_threshold_mm=1e-8, coverage="All inter-instance pairs at the declared pose only")
