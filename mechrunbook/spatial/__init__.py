"""Sampled 3-D mechanism kinematics. NumPy is optional at discovery time."""


def solve(request: dict) -> dict:
    """Recompute spatial poses from a schema-1 request, without modifying it."""
    from .solver import solve_request

    return solve_request(request)
