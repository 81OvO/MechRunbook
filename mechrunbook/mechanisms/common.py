def resolution(lengths):
    """Geometric validity and scale guard for the two planar models."""
    if min(lengths) < 1e-6 or max(lengths) > 1e9:
        raise ValueError("lengths must be in [1e-6, 1e9] mm")
    guard = 1e-9 * max(lengths)
    if min(lengths) <= guard:
        raise ValueError("length ratio outside numerical domain")
    return guard
