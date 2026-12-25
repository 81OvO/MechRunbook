"""python -m mechrunbook.verification {tools,bearings,span,run,sweep,clearance}"""
import json

from ..__main__ import Parser
from .cli import _commands, dispatch


def main():
    parser = Parser(prog="mechrunbook.verification", allow_abbrev=False)
    _commands(parser.add_subparsers(dest="operation", required=True))
    try:
        result = dispatch(parser.parse_args())
    except (ValueError, OSError, ArithmeticError, LookupError, TypeError, RuntimeError) as exc:
        result = dict(schema=1, status="ERROR", error=dict(type=type(exc).__name__, message=str(exc)))
    print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    return {"FAIL": 1, "ERROR": 2, "UNVERIFIED": 3}.get(result["status"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
