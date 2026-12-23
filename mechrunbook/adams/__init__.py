"""Independent, optional Adams Solver operations. Only run() launches Adams."""
from copy import deepcopy
from hashlib import sha256

from .. import __version__, api, artifacts
from ..sw.validation import local, new_output, require
from . import solver
from .controls import controls_check
from .evidence import diagnostics, observe
from .model import ROCKER, SLIDER, decks


def _result(op, status, **kwargs):
    return dict(schema=1, version=__version__, tool="adams " + op, operation=op,
                status=status, **kwargs)


def tools():
    return _result("tools", "OK", tools={
        "controls-check": "adams controls-check MODEL.adm CONFIG.json [--msg RUN.msg] (offline port and MSG inspection)",
        "probe": "adams probe (local launcher metadata, no license checkout)",
        "build": "adams build CASE --out NEW_DIR (ADM and ACF only)",
        "run": "adams run CASE --out NEW_DIR (generate internally, invoke licensed Solver)",
        "read": "adams read RUN_DIR (verify recorded evidence without Solver)",
        "check": "adams check RUN_DIR --tolerance VALUE UNIT [--out NEW_DIR] (compare with Python)",
    }, examples=deepcopy([SLIDER, ROCKER]), constraints={
        "CASE": "one JSON case or - for stdin. Physical lengths only. No bias, limits or scripts.",
        "period_s": [0.001, 86400], "steps": [4, 36000], "length_units": ["um","mm","cm","m"],
        "run": "Windows, trusted fixed-disk Program Files/MSC.Software/Adams Modeler/2024_1_1, "
               "matching launcher, license, fresh local ASCII directory without spaces",
        "scope": "standalone run: planar kinematics only, pin-ended link modeled as constant distance",
        "output": "observations.csv, phase_deg and observed_mm (inward) or observed_deg (upper rocker)",
        "precision": "six significant decimal digits in Adams R3 request fields",
        "evidence": "local integrity checks, not authenticated provenance. Keep solver logs private.",
    }, exit_codes={"0": "OK, PREPARED, SOLVED or PASS", "1": "FAIL", "2": "ERROR", "3": "UNVERIFIED"})


def check(folder, tolerance, *, out=None):
    """Check stored solver data without running Adams again."""
    from ..crosscheck import check_adams
    return check_adams(folder, tolerance, out=out)


def probe():
    install = solver.installation()
    return _result("probe", "OK", target=solver.VERSION, launcher_found=bool(install),
                   license="NOT_CHECKED", solver="NOT_RUN",
                   launcher_sha256=solver.LAUNCHER if install else None)


def _save(folder, name, content):
    with (folder / name).open("xb") as handle:
        handle.write(content)


def _load(folder, name):
    path = local(folder / name)
    require(path.is_file(), f"missing evidence: {name}")
    return artifacts._read(path, 8388608)


def _inputs(case):
    return {**decks(case), "case.json": artifacts._encode(case)}


def _manifest(case, files, exit_code=None):
    ran = exit_code is not None
    require(not ran or type(exit_code) is int and exit_code == 0, "unsuccessful Adams process")
    document = dict(schema=1, version=__version__, stage="run" if ran else "build",
                    status="SOLVED" if ran else "PREPARED", solver=solver.VERSION,
                    launcher_sha256=solver.LAUNCHER if ran else None,
                    exit_code=exit_code, case_sha256=api.digest(case),
                    evidence={name: ran for name in ("calculation", "measurement", "saved", "exited_cleanly")},
                    files={name: sha256(data).hexdigest() for name, data in files.items()})
    document["manifest_sha256"] = api.digest(document)
    return document


def _prepare(case, out, install=None):
    files = _inputs(case)
    folder = new_output(out)
    if install is not None:
        solver.validate_folder(folder, install)
    folder.mkdir(parents=True)
    for name, data in files.items():
        _save(folder, name, data)
    return folder, files


def build(case, out):
    """Create a self-contained model for inspection, without executing it."""
    folder, files = _prepare(case, out)
    document = _manifest(case, files)
    _save(folder, "manifest.json", artifacts._encode(document))
    return _result("build", "PREPARED", artifact=str(folder / "manifest.json"),
                   solver="NOT_RUN", evidence=document["evidence"])


def _process(folder, case, files):
    for name, data in files.items():
        require(_load(folder, name) == data, f"unexpected solver input: {name}")
    for name in ("model.msg", "console.log"):
        files[name] = _load(folder, name)
        diagnostics(files[name], case, name)
    files["model.req"] = _load(folder, "model.req")
    phases, observed = observe(files["model.req"], case)
    column = "observed_mm" if case["mechanism"] == "slider_crank" else "observed_deg"
    files["observations.csv"] = artifacts._csv_bytes({"phase_deg": phases, column: observed})
    return phases, observed


def run(case, out):
    """Run the installed solver against a new model, never an existing deck."""
    case = deepcopy(case)
    decks(case)
    install = solver.installation()
    require(install is not None, "supported Adams launcher unavailable on this host")
    folder, files = _prepare(case, out, install)
    code = solver.execute(folder, install)
    _process(folder, case, files)
    document = _manifest(case, files, code)
    _save(folder, "observations.csv", files["observations.csv"])
    _save(folder, "manifest.json", artifacts._encode(document))
    return _summary("run", folder)


def verified_series(folder):
    """Replay the evidence checks on recorded bytes, without invoking a solver."""
    folder = local(folder)
    document = artifacts.decode(_load(folder, "manifest.json"))
    require(isinstance(document, dict) and document.get("stage") == "run",
            "expected an Adams run directory")
    case = artifacts.decode(_load(folder, "case.json"))
    files = _inputs(case)
    phases, observed = _process(folder, case, files)
    require(_load(folder, "observations.csv") == files["observations.csv"],
            "observations.csv differs from recorded solver output")
    expected = _manifest(case, files, 0)
    require(api.digest(document) == api.digest(expected), "inconsistent Adams run manifest or evidence")
    return case, phases, observed, expected["evidence"]


def _summary(op, folder):
    case, phases, observed, evidence = verified_series(folder)
    return _result(op, "SOLVED", artifact=str(folder / "manifest.json"), id=case["id"],
                   mechanism=case["mechanism"], solver=solver.VERSION, points=len(phases),
                   csv=str(folder / "observations.csv"), evidence=evidence,
                   unit="mm" if case["mechanism"] == "slider_crank" else "deg",
                   sampled_min=min(observed), sampled_max=max(observed))


def read(folder):
    """Verify and summarize one completed run."""
    return _summary("read", local(folder))
