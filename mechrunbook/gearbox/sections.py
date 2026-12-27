"""Section probes in material and clear space, using the returned STEP solids."""
from ..solid.spec import require


def clamps(k, plan, imported):
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN, TopAbs_OUT

    classifiers = {}
    witness = []

    def probe(name, radius, z, inside=True):
        # The 3:4:5 direction avoids shaft keys, radial wrench slots and the split.
        point = [x+.8*radius,.6*radius,z]
        if name not in classifiers:
            items = [v for tag,v in imported.items() if tag.split("__")[0] == name]
            require(items, "missing component "+name)
            classifiers[name] = [BRepClass3d_SolidClassifier(v) for v in items]
        states = []
        for classifier in classifiers[name]:
            classifier.Perform(k.gp_Pnt(*point),1e-7)
            states.append(classifier.State())
        require(TopAbs_IN in states if inside else all(v == TopAbs_OUT for v in states),
                "STEP material mismatch at "+name+str(point))
        witness.append(dict(id=name, point_mm=point, inside=inside))

    dims = plan["dimensions"]
    for i,x in enumerate(plan["axis_x_mm"]):
        r = dims["journal_mm"][i]/2
        suffix = ("in","mid","out")[i]
        shaft = "shaft_"+suffix
        for side,wall,sign in (("L",0,1),("R",dims["depth_mm"],-1)):
            tag = str(i)+side
            spacer = "spacer_"+suffix+side
            # Sample both faces of the inner and outer ring at different radii.
            for radius in (r+2, r+10.5):
                for depth in (.05,13.95):
                    probe("bearing_"+tag, radius, wall+sign*depth)
            probe("retainer_"+tag, r+2, wall-sign*.05)
            probe(spacer, r+2, wall+sign*14.05)
            probe("case_upper", r+10.5, wall+sign*14.05)
            gap = dims["float_gap_mm"] if side == "R" else 0
            probe("cap_"+tag, r+10.5, wall-sign*(gap+.05))
            if gap > .0001:
                probe("cap_"+tag, r+10.5, wall-sign*gap/2, False)
            # The shaft thread shoulder is inboard, so the nut bears on the ring.
            relief = dims["bearing_clamp_relief_mm"]
            probe(shaft,r-.5,wall+sign*(relief-.05),False)
            probe(shaft,r-.5,wall+sign*(relief+.05))
            stage = 0 if side == "L" else 1
            if i not in (stage,stage+1):
                continue
            s = plan["stages"][stage]
            gear = "gear_"+str(stage+1)+("p","w")[i-stage]
            z = s["start_z_mm"] + (0 if side == "L" else s["width_mm"])
            end = z+sign*s["width_mm"]
            probe(spacer, r+2, z-sign*.05)
            probe(gear, r+2, z+sign*.05)
            probe(gear, r+2, end-sign*.05)
            probe(shaft, r+2, end+sign*.05)
            relief = dims["gear_clamp_relief_mm"]
            probe(shaft,r+.5,z+sign*(relief-.05),False)
            probe(shaft,r+.5,z+sign*(relief+.05))
    return witness
