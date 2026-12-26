"""Sampled spatial inverse dynamics. NumPy is only needed when solving."""


def solve(request: dict) -> dict:
    """Recompute motion, joint wrenches and motor/reducer screening from a request."""
    from .engine import solve_request

    return solve_request(request)
