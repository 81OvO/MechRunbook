"""Host-free hierarchical assembly and revision checks."""

from .. import __version__


def _report(operation):
    return dict(tool="assemblies " + operation, schema=1, version=__version__,
                units="mm", angle_unit="deg", native_status="NOT_RUN",
                engineering_release=False, manufacturing_release=False, safety_release=False,
                limits=["Static nominal rigid bodies and declared interfaces only",
                        "No motion, loads, tolerance analysis, native mates or manufacturing approval"])


def tools():
    return dict(_report("tools"), status="OK", api="mechrunbook.assemblies",
                guide="examples/assemblies/README.md",
                commands=["build INPUT --out NEW", "verify DIR --expect-sha256 MANIFEST_HASH"],
                example="examples/assemblies/nest.json",
                counterexample="examples/assemblies/wrong_axis.json",
                requires="cadquery-ocp-novtk 8 for build and verify")


def build(request, *, out=None):
    """Run an ordered set of revisions. Only this invocation can supply reusable results."""
    from .bundle import build as run
    return run(request, out=out)


def verify(root, *, expect_sha256):
    """Reconstruct all rounds without cross-revision reuse and match the pinned package."""
    from .bundle import verify as replay
    return replay(root, expect_sha256=expect_sha256)


__all__ = ["build", "tools", "verify"]
