"""Helical tooth geometry using tensor-product Hermite interpolants.

Transverse involute p(u) = Rb exp(i*u)(1-i*u), where u is the roll angle.
Each tooth surface is p(u) exp(i*twist*(v-.5)) at z = width*v. Two-end
derivatives determine the Bernstein control points directly. This avoids
chordal tooth meshes, accumulated loft twist and boolean joins per tooth.
"""
from cmath import exp
from math import atan, comb, factorial, pi, radians, sqrt

from ..solid.spec import require


def _controls(start, span, scale, *, involute=False, size):
    # The degree-n two-point Hermite remainder is bounded componentwise
    # by max|f^(n+1)| * (1/4)^((n+1)/2) / (n+1)! on the unit interval.
    if span == 0:
        return [scale*exp(1j*start)]*2
    for n in range(3, 20, 2):
        factor = (n+3) if involute else 1
        if size*factor*(abs(span)/2)**(n+1)/factorial(n+1) < 1e-10:
            break

    def endpoint(angle, delta):
        # P_k = sum_j C(k,j) * f^(j)(0) / (n falling j).
        terms = []
        for j in range((n+1)//2):
            v = scale*exp(1j*angle) * (1j*delta)**j
            if involute:
                v *= 1 - j - 1j*angle
            terms.append(v/(comb(n, j)*factorial(j)))
            yield sum(comb(j, k)*t for k, t in enumerate(terms))

    return [*endpoint(start, span), *reversed(list(endpoint(start+span, -span)))]


def _profile(d):
    n = d["teeth"]
    root, tip, base = (d[k+"_diameter_mm"]/2 for k in ("root", "tip", "base"))
    pitch = 2*pi/n
    # A tiny truncation avoids the singular zero tangent at u=0. If the
    # root is below this point, connect it to the involute radially.
    u0 = sqrt((d["involute_start_diameter_mm"]/(2*base))**2-1)
    u1 = sqrt((tip/base)**2-1)
    a = d["base_half_angle_rad"]
    start = a - (u0 - atan(u0))
    end = d["tip_half_angle_rad"]
    flank = _controls(u0, u1-u0, base*exp(-1j*a), involute=True, size=base)
    spans = [flank, _controls(-end, 2*end, tip, size=tip),
             [p.conjugate() for p in reversed(flank)]]
    if d["root_transition_mm"]:
        foot = root*exp(-1j*start)
        spans.insert(0, [foot, flank[0]])
        spans.append([flank[0].conjugate(), foot.conjugate()])
    spans.append(_controls(start, pitch-2*start, root, size=root))
    return spans


def wheel(k, d):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid, BRepBuilderAPI_Sewing
    from OCP.BRepLib import BRepLib
    from OCP.Geom import Geom_BezierSurface
    from OCP.collections import Array2_gp_Pnt
    from OCP.gp import gp_Pln

    w, n = d["width_mm"], d["teeth"]
    spans = _profile(d)
    twist = radians(d["twist_deg"])
    helix = _controls(-twist/2, twist, 1, size=d["tip_diameter_mm"]/2)
    sewing = BRepBuilderAPI_Sewing(1e-6)
    ends = [k.BRepBuilderAPI_MakeWire(), k.BRepBuilderAPI_MakeWire()]
    for t in range(n):
        angle = radians(d["phase_deg"]) + 2*pi*t/n
        spin = exp(1j*angle)
        for controls in spans:
            poles = Array2_gp_Pnt(1, len(controls), 1, len(helix))
            for i, p in enumerate(controls):
                for j, q in enumerate(helix):
                    xy = spin*p*q
                    poles.SetValue(i+1, j+1, k.gp_Pnt(xy.real, xy.imag, w*j/(len(helix)-1)))
            patch = Geom_BezierSurface(poles)
            sewing.Add(k.BRepBuilderAPI_MakeFace(patch, 1e-9).Face())
            for end, wire in enumerate(ends):
                wire.Add(k.BRepBuilderAPI_MakeEdge(patch.VIso(end)).Edge())
    for z, wire in zip((0, w), ends):
        plane = gp_Pln(k.gp_Pnt(0, 0, z), k.gp_Dir(0, 0, 1))
        require(wire.IsDone() and wire.Wire().Closed(), "open gear profile")
        sewing.Add(k.BRepBuilderAPI_MakeFace(plane, wire.Wire(), True).Face())
    sewing.Perform()
    require(sewing.NbFreeEdges() == 0 and sewing.NbMultipleEdges() == 0, "open or non-manifold tooth shell")
    wheel = BRepBuilderAPI_MakeSolid(k.TopoDS.Shell(sewing.SewedShape())).Solid()
    require(BRepLib.OrientClosedSolid_s(wheel), "inconsistent wheel orientation")
    return wheel
