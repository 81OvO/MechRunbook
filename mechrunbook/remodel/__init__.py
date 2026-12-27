"""Offline direct editing of pinned neutral STEP solids and occurrences."""
from .. import __version__


def _header(op):
    return dict(tool="remodel " + op, schema=1, version=__version__, units="mm",
                native_status="NOT_RUN", native_history="NOT_AVAILABLE_FROM_BREP",
                engineering_release=False, manufacturing_release=False, safety_release=False)


def tools():
    """Return the command catalogue without loading Open CASCADE."""
    return dict(_header("tools"), status="OK", api="mechrunbook.remodel",
                guide="examples/remodel/README.md",
                commands=["scan STEP", "build INPUT --out NEW",
                          "verify DIR --expect-sha256 MANIFEST_HASH"],
                operations=["resize", "pattern", "offset", "replace"],
                example_generator="examples/remodel/make_case.py NEW",
                example="NEW/change.json", counterexample="NEW/ambiguous.json",
                scope="Direct edits of analytic features and rigid, datum-based occurrence replacement",
                limits=["Closed STEP solids in world coordinates", "No native mates or feature tree",
                        "Nominal geometry only", "No manufacturing or safety release"])


def scan(source):
    """Read a local STEP part or assembly and enumerate geometric selectors."""
    from .bundle import scan as _scan
    return _scan(source)


def build(request, *, out, base_dir="."):
    """Edit a pinned STEP with paths relative to base_dir. Write to a new directory."""
    from .bundle import build as _build
    return _build(request, out=out, base_dir=base_dir)


def verify(root, *, expect_sha256):
    """Regenerate an entire result from its archived inputs and compare every byte."""
    from .bundle import verify as _verify
    return _verify(root, expect_sha256=expect_sha256)


__all__ = ["tools", "scan", "build", "verify"]
