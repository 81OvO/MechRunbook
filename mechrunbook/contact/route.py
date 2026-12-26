"""Search a finite grid of joint coordinates. Every traversed edge needs proof."""
from collections import deque

from ..api import digest


def neighbors(node, grid):
    for i, values in enumerate(grid):
        for k in (node[i] - 1, node[i] + 1):
            if 0 <= k < len(values):
                yield node[:i] + (k,) + node[i+1:]


def search(proof, state, start, finish):
    grid = proof.model.grid

    def point(node):
        return tuple(values[k] for values, k in zip(grid, node))

    def index(q):
        return tuple(values.index(x) for values, x in zip(grid, q))

    root, goal = index(start), index(finish)
    queue, parent, bounds = deque([root]), {root: None}, {}
    rejected, attempted = [], 0
    while queue:
        node = queue.popleft()
        for nxt in neighbors(node, grid):
            if nxt in parent:
                continue
            x, y = point(node), point(nxt)
            check = proof.cover(state, x, y)
            attempted += 1
            if check["status"] != "PASS":
                if check["reason"] == "budget":
                    return dict(check, edge=[list(x), list(y)], attempted_edges=attempted)
                rejected.append((nxt, dict(check, edge=[list(x), list(y)])))
                continue
            parent[nxt], bounds[nxt] = node, check["clearance_lower_mm"]
            if nxt == goal:
                path, lower = [], None
                while nxt != root:
                    path.append(list(point(nxt)))
                    if bounds[nxt] is not None:
                        lower = bounds[nxt] if lower is None else min(lower, bounds[nxt])
                    nxt = parent[nxt]
                path.append(list(start))
                return dict(status="PASS", route=path[::-1], clearance_lower_mm=lower,
                            verified_edges=len(path)-1, attempted_edges=attempted,
                            rejected_edges=len(rejected), rejected_example=rejected[0][1] if rejected else None)
            queue.append(nxt)
    # Retain the cut from certified-reachable nodes to the remaining grid.
    # An undecided edge on the cut prevents a claim of graph infeasibility.
    cut = [edge for target, edge in rejected if target not in parent]
    unknown = [edge for edge in cut if edge["status"] == "UNVERIFIED"]
    assert cut
    representative = unknown[0] if unknown else cut[0]
    return dict(status="UNVERIFIED" if unknown else "FAIL",
                reason="unresolved_grid_cut" if unknown else "no_feasible_grid_route",
                reachable_vertices=len(parent), attempted_edges=attempted, cut_edges=len(cut),
                unresolved_edges=len(unknown), cut_sha256=digest(cut), cut_examples=cut[:12],
                representative=representative)

