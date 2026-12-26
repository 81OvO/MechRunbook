"""CLI transport for sampled spatial motion. Keep discovery independent of NumPy."""
from hashlib import sha256
import json

from . import __version__


GROUPS = {
    "spatial": "solve spatial joint trajectories, closure constraints and pose targets",
    "multibody": "compute inverse dynamics, interface loads and drive margins",
}

_LIMIT = 64 * 1024 * 1024


def descriptions():
    return {name: f"{name} solve INPUT -> {purpose}" for name, purpose in GROUPS.items()}


def register(commands):
    for name, purpose in GROUPS.items():
        group = commands.add_parser(name, allow_abbrev=False, help=purpose)
        ops = group.add_subparsers(dest="operation", required=True)
        ops.add_parser("tools", allow_abbrev=False)
        task = ops.add_parser("solve", allow_abbrev=False)
        task.add_argument("source", help="JSON file or - for stdin")
        task.add_argument("--expect-sha256", help="SHA-256 of the original input bytes")


def tools(name):
    return dict(tool=f"{name} tools", status="OK", version=__version__, schema=1,
                purpose=GROUPS[name], commands=["solve INPUT [--expect-sha256 HEX]"],
                api=f"mechrunbook.{name}.solve", example=f"examples/{name}/good.json",
                counterexample=f"examples/{name}/bad.json", guide=f"examples/{name}/README.md",
                solve_requires=["NumPy"], max_input_bytes=_LIMIT, continuous_check=False,
                native_status="NOT_RUN", safety_release=False, engineering_release=False,
                exit_codes={"0": "tools or solved", "1": "failed criterion",
                            "2": "input or execution error", "3": "unverified"})


def dispatch(args):
    if args.operation == "tools":
        return tools(args.tool)
    from . import artifacts
    raw = artifacts._read(args.source, _LIMIT)
    digest = sha256(raw).hexdigest()
    if args.expect_sha256 is not None and args.expect_sha256.lower() != digest:
        raise ValueError("motion input digest mismatch")
    obj = artifacts.decode(raw)
    if type(obj) is not dict:
        raise ValueError("expected a JSON object")
    try:
        if args.tool == "spatial":
            from .spatial import solve
        elif args.tool == "multibody":
            from .multibody import solve
        else:
            raise ValueError("unknown solver")
        result = solve(obj)
    except ImportError as exc:
        raise RuntimeError(f"{args.tool} solve requires NumPy in the selected Python "
                           f"environment (PowerShell: MECHRUNBOOK_NUMPY). {exc}") from exc
    json.dumps(result, allow_nan=False)
    return dict(result, tool=f"{args.tool} solve", request_sha256=digest)
