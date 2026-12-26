"""Map fixed-world wrenches and distributed supports onto exterior TRI3 facets."""

from copy import deepcopy
import re

from .elements import _faces, array
from .mesh import _axis, _fields, _number, _vector


UNITS = {"time": "s", "point": "m", "force": "N", "moment": "N*m"}


def _patch(x, faces, selector):
    """Select whole exterior facets. No approximate nearest-node snapping."""
    import numpy as np

    if type(selector) is dict and "face" in selector:
        _fields(selector, {"face"}, {"window_mm"})
        name = selector["face"]
        if type(name) is not str or not re.fullmatch("[xyz]_(min|max)", name):
            raise ValueError("expected an extreme face such as x_min or z_max")
        axis = _axis(name[0])
        value = (min if name.endswith("min") else max)(x[:, axis])
    else:
        _fields(selector, {"axis", "value_mm"}, {"window_mm"})
        axis = _axis(selector["axis"])
        value = _number(selector["value_mm"], "value_mm")
    tol = max(1e-10, 32*np.spacing(np.abs(x).max()))
    inside = np.abs(x[:, axis]-value) <= tol
    if "window_mm" in selector:
        window = selector["window_mm"]
        if type(window) is not list or len(window) != 2:
            raise ValueError("expected two corners for window_mm")
        lo, hi = (_vector(c, "window_mm") for c in window)
        if (lo > hi).any():
            raise ValueError("reversed window_mm corners")
        inside &= ((x >= lo-tol) & (x <= hi+tol)).all(axis=1)
    tri = faces[inside[faces].all(axis=1)]
    if not len(tri):
        raise ValueError("no exterior triangles in requested patch")
    ids, inv = np.unique(tri, return_inverse=True)
    f = inv.reshape(-1, 3)
    r = x[ids]-x[ids[0]]
    a, b, c = r[f].transpose(1, 0, 2)
    area = .5*np.linalg.norm(np.cross(b-a, c-a), axis=1)
    total = float(area.sum())
    if not (area > 0).all() or not total > 0:
        raise ValueError("degenerate boundary triangles")
    # P1 surface shape functions integrate to A/3. The corresponding
    # consistent mass matrix is A/12 times (I + ones(3,3)).
    w = np.bincount(f.ravel(), weights=np.repeat(area/(3*total), 3))
    w /= w.sum()
    center = w @ r
    rel = r-center
    h = np.zeros_like(r)
    weighted = (rel[f] + rel[f].sum(axis=1, keepdims=True))*area[:, None, None]/(12*total)
    np.add.at(h, f, weighted)
    h -= w[:, None]*h.sum(axis=0)
    q = rel.T @ h
    inertia = np.trace(q)*np.eye(3)-q
    summary = dict(patch=deepcopy(selector), triangles=len(tri), nodes=len(ids),
                   area_mm2=total, centroid_mm=(x[ids[0]]+center).tolist())
    return dict(ids=ids, weights=w, h=h, inertia=inertia, origin=x[ids[0]],
                center=center, summary=summary)


def _pairs(x, patch, other, direction):
    """A pair of like meshes may be translated along the link direction."""
    import numpy as np
    from scipy.spatial import cKDTree

    a, b = patch["ids"], other["ids"]
    if len(a) != len(b) or np.intersect1d(a, b).size:
        raise ValueError("link patches require equal counts of distinct nodes")
    shift = x[b].mean(axis=0)-x[a].mean(axis=0)
    dist, j = cKDTree(x[b]).query(x[a]+shift)
    arms = x[b[j]]-x[a]
    if (np.unique(j).size != len(b)
            or dist.max() > max(1e-9, 64*np.spacing(np.abs(x).max()))
            or (np.linalg.norm(np.cross(arms, direction), axis=1) >
                1e-8*np.linalg.norm(arms, axis=1)).any()
            or not np.allclose(patch["weights"], other["weights"][j], rtol=1e-8, atol=0)):
        raise ValueError("expected matching translated patches and axial direction")
    return b[j].tolist()


def _constraints(x, faces, supports, connections):
    import numpy as np

    fixed = np.zeros_like(x, dtype=bool)
    links, constrained, connected = [], [], []
    for row in supports:
        _fields(row, {"patch", "axes"})
        axes = row["axes"]
        if (type(axes) is not str or not axes or set(axes)-set("xyz")
                or len(set(axes)) != len(axes)):
            raise ValueError("support axes must be a nonempty subset of xyz")
        patch = _patch(x, faces, row["patch"])
        fixed[np.ix_(patch["ids"], [_axis(c) for c in axes])] = True
        constrained.append(dict(**patch["summary"], axes=axes))
    for row in connections:
        _fields(row, {"patch", "direction", "k_N_mm"}, {"other_patch", "gap_mm"})
        patch = _patch(x, faces, row["patch"])
        k = _number(row["k_N_mm"], "k_N_mm", 1e-12, 1e15)
        d = _vector(row["direction"], "direction")
        if abs(np.linalg.norm(d)-1) > 1e-8:
            raise ValueError("connection direction must be a unit vector")
        d /= np.linalg.norm(d)
        gap = row.get("gap_mm")
        if gap is not None:
            gap = _number(gap, "gap_mm", 0)
        other = None
        peers = [None]*len(patch["ids"])
        if "other_patch" in row:
            other = _patch(x, faces, row["other_patch"])
            peers = _pairs(x, patch, other, d)
        if len(links)+len(peers) > 60000:
            raise ValueError("too many distributed links")
        connected.append(dict(**patch["summary"], other=other["summary"] if other else None,
                              first_link=len(links), direction=d.tolist(), k_N_mm=k, gap_mm=gap))
        for i, j, w in zip(patch["ids"], peers, patch["weights"], strict=True):
            if k*w < 1e-12:
                raise ValueError("distributed stiffness below 1e-12 N/mm")
            links.append(dict(node=int(i), other=j, direction=d.tolist(),
                              k_N_mm=float(k*w), gap_mm=gap))
    return fixed, links, constrained, connected


def _recipient(row):
    pair = row["body"], row["interface"]
    for label in pair:
        if (type(label) is not str or not 1 <= len(label) <= 128
                or not label.isprintable() or label.strip() != label):
            raise ValueError("expected body and interface identifiers")
    return pair


def _wrench(x, patch, row):
    """Consistent nodal equivalents of a constant plus linear traction field."""
    import numpy as np

    if row["units"] != UNITS or row["frame"] != "world":
        raise ValueError("expected world loads in s, m, N, N*m")
    point = 1000*_vector(row["point_m"], "point_m", lo=-1e5, hi=1e5)
    force = _vector(row["force_N"], "force_N", lo=-1e12, hi=1e12)
    moment = 1000*_vector(row["moment_Nm"], "moment_Nm", lo=-1e12, hi=1e12)
    # About the area centroid C, M_C = M_P + (P-C) cross F. A traction
    # proportional to omega cross (x-C) adds no net force and moment J omega.
    arm = point-patch["origin"]-patch["center"]
    couple = moment+np.cross(arm, force)
    omega = np.linalg.solve(patch["inertia"], couple)
    nodal = patch["weights"][:, None]*force + np.cross(omega, patch["h"])
    if not (np.abs(nodal) <= 1e15).all():
        raise ValueError("nonfinite or excessive equivalent nodal force")
    actual = nodal.sum(axis=0)
    measured = np.cross(x[patch["ids"]]-point, nodal).sum(axis=0)
    df, dm = float(np.linalg.norm(actual-force)), float(np.linalg.norm(measured-moment))
    # Bound errors against the requested wrench, including pure couples.
    if (not df <= 1e-8*max(1., np.linalg.norm(force))
            or not dm <= 1e-8*max(1., np.linalg.norm(moment), np.linalg.norm(couple))):
        raise ValueError("nodal force or moment mapping failed balance check")
    return nodal, dict(**deepcopy(row), point_mm=point.tolist(), mapped_force_N=actual.tolist(),
                       mapped_moment_N_mm=measured.tolist(), centroid_moment_N_mm=couple.tolist(),
                       force_error_N=df, moment_error_N_mm=dm)


def map_model(nodes_mm, tets, supports, connections, interfaces, loads):
    """Return fixed DOFs, springs, (time,node,xyz) forces and mapping evidence."""
    import numpy as np

    x = array(nodes_mm, "nodes_mm")
    t = array(tets, "tets", "iu")
    if (x.ndim != 2 or x.shape[1] != 3 or t.ndim != 2 or t.shape[1] != 4
            or not 4 <= len(x) <= 12000 or not 1 <= len(t) <= 60000
            or t.min() < 0 or t.max() >= len(x)):
        raise ValueError("expected a TET4 mesh with valid node indices")
    for rows in (supports, connections, interfaces):
        if type(rows) is not list or len(rows) > 128:
            raise ValueError("expected up to 128 supports, connections or interfaces")
    if (not interfaces or type(loads) is not list or not 1 <= len(loads) <= 10000
            or len(loads) % len(interfaces)):
        raise ValueError("expected complete load frames for the configured interfaces")
    frames = len(loads)//len(interfaces)
    if frames*len(x) > 1000000 or frames*len(t) > 300000:
        raise ValueError("too many node or element states")
    faces = _faces(t)
    fixed, links, constrained, connected = _constraints(x, faces, supports, connections)
    selected, patches = [], {}
    for row in interfaces:
        _fields(row, {"body", "interface", "patch"})
        key = _recipient(row)
        if key in patches or (patches and key[0] != interfaces[0]["body"]):
            raise ValueError("expected distinct interfaces on one receiving body")
        patch = _patch(x, faces, row["patch"])
        if not np.linalg.cond(patch["inertia"]) <= 1e12:
            raise ValueError("ill-conditioned load patch for a distributed moment")
        patches[key] = patch
        selected.append(dict(body=key[0], interface=key[1], **patch["summary"]))
    times, seen, evidence = [], set(), []
    forces = np.zeros((frames, len(x), 3))
    for i, row in enumerate(loads):
        _fields(row, {"body", "interface", "units", "time_s", "frame", "point_m",
                      "force_N", "moment_Nm"}, {"input_sha256"})
        pin = row.get("input_sha256")
        if (pin != loads[0].get("input_sha256") or ("input_sha256" in row and
                (type(pin) is not str or not re.fullmatch("[0-9a-f]{64}", pin)))):
            raise ValueError("mismatched motion input digest")
        time = _number(row["time_s"], "time_s", -1e12, 1e12)
        frame, index = divmod(i, len(interfaces))
        if index == 0:
            if times and time <= times[-1]:
                raise ValueError("load frames must increase strictly in time")
            times.append(time)
            seen.clear()
        key = _recipient(row)
        if time != times[-1] or key not in patches or key in seen:
            raise ValueError("each frame requires one matching load per interface")
        seen.add(key)
        patch = patches[key]
        nodal, info = _wrench(x, patch, row)
        forces[frame, patch["ids"]] += nodal
        evidence.append(info)
    return fixed, links, forces, dict(time_s=times, supports=constrained, connections=connected,
                                      interfaces=selected, loads=evidence)
