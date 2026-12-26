"""File and stdin transport for offline evidence reviews. No dynamic plugins."""
import hashlib
import json
import math
from pathlib import Path
import sys

from . import __version__

GROUPS = {
    "supply": ("batch", "check catalog sources, substitution interfaces, quantities and delivered cost"),
    "rotary": ("rotary", "plan a pin-mounted lever or audit native issue, replacement and relocated motion"),
    "reopen": ("fixture", "check packaged references, body readback, relocation and host exit"),
    "articulation": ("indexer", "reconstruct spatial joint motion, both travel stops and overpush"),
    "sweep": ("transfer", "bound joint domains, loaded paths and staged installation"),
    "contact": ("bore", "check continuous solid motion, fixture handoffs and service routes"),
    "structural": ("press", "review loads, solid stress histories, local fatigue and modal evidence"),
}


def descriptions():
    return {name: f"{name} review INPUT -> {summary}" for name, (_, summary) in GROUPS.items()}


def tools(name):
    example, summary = GROUPS[name]
    extra = {}
    if name == "contact":
        extra = dict(modes=["path", "domain", "route"], dependency="optional Open CASCADE (OCP 8)",
                     units=["mm", "deg", "s"], operations=["install", "remove", "service"],
                     scope="continuous nominal solid pairs, finite grid routing")
    return dict(tool=f"{name} tools", status="OK", version=__version__, schema=1,
                purpose=summary, commands=["review INPUT [--expect-sha256 HEX]" + (" [--package DIR]" if name in ("reopen", "rotary", "supply") else "")],
                api=f"mechrunbook.{name}.review", example=f"examples/{name}/{example}.json",
                guide=f"examples/{name}/README.md", native_status="NOT_RUN", **extra,
                safety_release=False, engineering_release=False,
                exit_codes={"0": "tools or scoped pass", "1": "failed criterion",
                            "2": "input or execution error", "3": "unverified"})


def register(commands):
    for name, (_, summary) in GROUPS.items():
        group = commands.add_parser(name, allow_abbrev=False, help=summary)
        ops = group.add_subparsers(dest="operation", required=True)
        ops.add_parser("tools", allow_abbrev=False)
        task = ops.add_parser("review", allow_abbrev=False)
        if name in ("reopen", "rotary", "supply"):
            task.add_argument("--package", help="inspect the local capture or hash the listed files")
        task.add_argument("source", help="JSON file or - for stdin")
        task.add_argument("--expect-sha256", help="independently retained digest of input bytes")


def _unique(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("duplicate JSON key")
    return obj


def _number(s):
    x = float(s)
    if not math.isfinite(x):
        raise ValueError("non-finite JSON number")
    return x


def dispatch(args):
    name = args.tool
    if args.operation == "tools":
        if name == "supply":
            from .supply import tools as describe_supply
            return describe_supply()
        return tools(name)
    if name == "reopen":
        from .reopen import review
    elif name == "rotary":
        from .rotary import review
    elif name == "supply":
        from .supply import review
    elif name == "articulation":
        from .articulation import review
    elif name == "structural":
        from .structural import review
    elif name == "contact":
        from .contact import review
    else:
        from .sweep import review
    size = 64 * 1024 * 1024
    if args.source == "-":
        raw = sys.stdin.buffer.read(size + 1)
    else:
        with Path(args.source).open("rb") as f:
            raw = f.read(size + 1)
    if len(raw) > size:
        raise ValueError("review input exceeds 64 MiB")
    digest = hashlib.sha256(raw).hexdigest()
    if args.expect_sha256 is not None and args.expect_sha256.lower() != digest:
        raise ValueError("review input digest mismatch")
    if name == "supply":
        from .supply.spec import decode
        data, digest = decode(raw, digest)
    else:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique,
                          parse_float=_number, parse_constant=_number)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    try:
        result = review(data, package=args.package) if name in ("reopen", "rotary", "supply") else review(data)
        json.dumps(result, allow_nan=False)
    except AttributeError as exc:
        raise ValueError("invalid nested review record") from exc
    return dict(result, tool=f"{name} review", schema=1, version=__version__,
                request_sha256=digest, native_status=result.get("native_status","NOT_RUN") if name=="rotary" else "NOT_RUN",
                safety_release=False, engineering_release=False)
