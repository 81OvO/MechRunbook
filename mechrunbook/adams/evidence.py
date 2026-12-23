"""Strict reader for one Adams R3 time history and its companion diagnostics."""
from math import atan2, cos, degrees, hypot, isfinite, sin, tau
import re

from ..sw.validation import require
from .model import decks, parameters
from .solver import VERSION


def diagnostics(raw, case, name):
    # Only the generated case and one completed simulation are accepted.
    msg = raw.decode("ascii", errors="replace")
    require(not re.search(r"\b(?:error|fatal|aborted|denied|failed)\b|not recognized as|"
                          r"cannot find the path", msg, re.I), f"solver diagnostic in {name}")
    sources = decks(case)
    title = sources["model.adm"].decode().splitlines()[0]
    simulate = sources["model.acf"].decode().splitlines()[2]
    lines = [line.strip() for line in msg.splitlines()]
    expected = ["command: FILE/MODEL=model.adm, OUTPUT_PREFIX=model",
                "command: " + simulate, "command: STOP"]
    require([line for line in lines if line.startswith("command:")] == expected,
            f"wrong Adams commands in {name}")
    cursor = 0
    for token in ("Version: " + VERSION, expected[0], title, expected[1],
                  "Begin Simulation", "End Simulation", expected[2], "Finished -----"):
        require(msg.count(token) == 1 and msg.find(token) >= cursor,
                f"incomplete Adams simulation in {name}: {token}")
        cursor = msg.find(token) + len(token)


def _values(line, count):
    items = line.split()
    require(len(items) == count and all(re.fullmatch(r"-?\d\.\d{5}E[+-]\d{2,3}", s)
                                        for s in items), "unexpected Adams REQ row")
    values = [float(s) for s in items]
    require(all(isfinite(x) for x in values), "non-finite Adams value")
    return values


def observe(raw, case):
    p, period = parameters(case)
    n = case["steps"]
    lines = raw.decode("ascii").splitlines()
    require(len(lines) == 4 + 2 * (n + 1), "wrong Adams REQ frame count")
    title = decks(case)["model.adm"].decode().splitlines()[0]
    require(re.fullmatch(r"\s*A\.R3\s+\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\s+0\s+0\s+3D\s*", lines[0])
            and lines[1].strip() == title
            and lines[2].split() == ["1", "MMKGS_N_RACA", "1.000000000000000E+03"]
            and lines[3].split() == ["1", "5", "0", "0", "0"], "wrong REQ header or units")
    results = []
    r = p["crank"]
    length = p["rod"] if "rod" in p else p["coupler"]
    previous = -1.0
    # The R3 text writer stores six significant digits. Bounds here cover
    # quantization and constraint residuals only, never user acceptance limits.
    for k in range(n + 1):
        t, = _values(lines[4 + 2*k], 1)
        expected = period * k / n
        require(t > previous and abs(t - expected) <= 5.01e-6 * expected,
                f"missing or misplaced time sample {k}")
        previous = t
        ax, ay, x, y, dx, dy = _values(lines[5 + 2*k], 6)
        phi = tau * k / n
        require(hypot(ax - r*cos(phi), ay - r*sin(phi)) <= 6e-6 * r + 1e-8,
                f"incorrect crank phase at sample {k}")
        if "rod" in p:
            bx = r + length - x
            require(dx > 0 and abs(y) <= 1e-8 + 1e-10 * length,
                    f"invalid slider branch at sample {k}")
            results.append(x)
        else:
            bx = p["ground"] + x
            require(y > 0 and abs(hypot(x, y) - p["rocker"]) <= 6e-6 * p["rocker"] + 1e-8,
                    f"invalid rocker branch at sample {k}")
            results.append(degrees(atan2(y, x)))
        require(abs(hypot(dx, dy) - length) <= 6e-6 * length + 1e-8
                and hypot(bx - ax - dx, y - ay - dy) <= 2e-5 * max(p.values()) + 1e-8,
                f"invalid linkage closure at sample {k}")
    return tuple(360 * k / n for k in range(n + 1)), tuple(results)
