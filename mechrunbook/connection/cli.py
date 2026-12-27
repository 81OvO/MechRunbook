"""Single-request command group and deterministic field replay."""

from hashlib import sha256
from pathlib import Path

from .. import __version__
from ..fem3d.cli import _read, _request
from ..fem3d.study import encoded
from .study import BACKEND, LIMITATIONS, UNITS, solve


def register(commands):
    group = commands.add_parser("connection", allow_abbrev=False, help="solve preloaded contact on paired supports")
    ops = group.add_subparsers(dest="operation", required=True)
    ops.add_parser("tools", allow_abbrev=False)
    run = ops.add_parser("solve", allow_abbrev=False)
    run.add_argument("source", help="JSON file or - for stdin")
    run.add_argument("--out", help="new directory for results and fields")
    run.add_argument("--expect-sha256", help="digest of the original request bytes")
    check = ops.add_parser("verify", allow_abbrev=False)
    check.add_argument("folder")
    check.add_argument("--expect-sha256", required=True, help="trusted digest of the original request bytes")
    check.add_argument("--expect-manifest-sha256", help="trusted digest of the original manifest bytes")


def tools():
    return dict(tool="connection tools", schema=1, version=__version__, status="OK", solver=BACKEND,
                api="mechrunbook.connection.solve(request)", dependencies=["NumPy", "SciPy"],
                guide="examples/connection/README.md", example="examples/connection/clamped.json",
                negative="examples/connection/overload.json",
                commands=["solve INPUT [--out NEW] [--expect-sha256 HEX]",
                          "verify DIR --expect-sha256 HEX [--expect-manifest-sha256 HEX]"],
                units=UNITS.copy(), frame="world", level_range=[1, 7], joints=["coulomb"],
                preload="force_then_lock", fatigue="last_block",
                exit_codes={"0": "tools or scoped solution", "1": "failed criterion",
                            "2": "input, replay or execution error", "3": "unverified"},
                native_status="NOT_RUN", engineering_release=False, safety_release=False,
                limitations=LIMITATIONS.copy())


def _compute(raw, pin, export):
    result = solve(_request(raw, pin))
    data = result.pop("fields")
    result.update(tool="connection solve", request_sha256=sha256(raw).hexdigest())
    files = {}
    if export:
        files.update({"input.json": raw, "summary.json": encoded(result), "fields.json": encoded(data)})
        files["manifest.json"] = encoded(dict(schema=1, solver=BACKEND, version=__version__,
                                               files={k: sha256(v).hexdigest() for k, v in files.items()}))
        result["manifest_sha256"] = sha256(files["manifest.json"]).hexdigest()
    return result, files


def _verify(args):
    base = Path(args.folder)
    if base.is_symlink() or base.is_junction() or not base.is_dir():
        raise ValueError("expected a regular study directory")
    if {p.name for p in base.iterdir()} != {"input.json", "summary.json", "fields.json", "manifest.json"}:
        raise ValueError("unexpected or missing study files")
    for path in base.iterdir():
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("expected unique regular files in study directory")
    if args.expect_manifest_sha256 is not None:
        if sha256(_read(base/"manifest.json")).hexdigest() != args.expect_manifest_sha256.lower():
            raise ValueError("manifest digest mismatch")
    result, files = _compute(_read(base/"input.json"), args.expect_sha256, True)
    for name, data in files.items():
        path = base/name
        if path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError(f"stale or changed study file on recomputation: {name}")
    return dict(result, tool="connection verify", replay="MATCH")


def dispatch(args):
    if args.operation == "tools":
        return tools()
    if args.operation == "verify":
        return _verify(args)
    base = Path(args.out) if args.out is not None else None
    if base is not None and (base.exists() or base.is_symlink() or base.is_junction()):
        raise ValueError("choose a new output directory")
    raw = _read(args.source, stdin=args.source == "-")
    result, files = _compute(raw, args.expect_sha256, base is not None)
    if base is not None:
        base.mkdir(parents=True, exist_ok=False)
        for name, data in files.items():
            with (base/name).open("xb") as f:
                f.write(data)
    return result

