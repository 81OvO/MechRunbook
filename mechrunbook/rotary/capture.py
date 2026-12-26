"""Inspect a local ExampleLab record. Never launch the tool or open a CAD document."""
from hashlib import sha256
import json
from pathlib import Path
import runpy

from ..review_cli import _number, _unique
from ..sweep import require
from .design import INPUT
from .evidence import Fault, check, raw_trace, records

ROOT = Path(__file__).resolve().parents[2]


def decode(raw):
    return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=_unique,
                      parse_float=_number,parse_constant=_number)


def inspect(design,reference,folder):
    root=Path(folder).absolute()
    lab=root/"lab"
    # Load only the trusted source tree's own offline readers, never capture-supplied code.
    tools=runpy.run_path(str(ROOT/"examples/sw/advanced/run.py"))
    project=tools["rotary"]
    ordinary=project["ordinary"]
    ordinary(root,True)
    ordinary(lab,True)
    seen={}
    def read(key,lines=False):
        path=root/key
        ordinary(path)
        raw=path.read_bytes()
        seen[key]=sha256(raw).hexdigest()
        return [decode(x) for x in raw.splitlines()] if lines else decode(raw)

    supervisor,worker=[read("lab/"+key+".json") for key in ("supervisor","worker")]
    before,after=read("before.json"),read("after.json")
    events=read("lab/events.jsonl",True)
    execution=read("execute.json")
    def select(stage):
        return [e["details"] for e in events if e["stage"]==stage]
    mode=before["axis"]
    require(mode in project["MODES"],"not a rotary operation")
    issue=mode=="rotary-issue"
    warnings=[r for stage in ("open","rotary_edit") for r in select(stage) if r.get("w")]
    errors=[d[k] for d in (worker,supervisor) for k in ("error","operation_error","shutdown_error") if d.get(k)]
    exits=[d.get("sw_exit_code") for d in (supervisor,worker)]
    exit_status="FAIL" if any(x not in (0,None) for x in exits) else "UNVERIFIED"
    if all(type(x) is int and x==0 for x in exits) and all(
            d.get("sw_exit_confirmed") is True and d.get("sw_exit_hex")=="0x00000000"
            for d in (supervisor,worker)):
        exit_status="PASS"
    result=dict(mode="capture",operation=mode,functional_status="UNVERIFIED",host_status="UNVERIFIED",
                warnings=warnings,errors=errors,worker_exit_code=supervisor.get("worker_exit_code"),
                sw_exit_hex=worker.get("sw_exit_hex"),supervisor_code=execution["code"],
                observed_exit_codes=exits,exit_status=exit_status,recorded_steps=len(select("rotary")),
                recorded_drag_samples=len(select("rotary_sample")),motion_source="drag_api",
                evidence_sha256=seen,strict_receipt=False,native_status="UNVERIFIED")
    if (lab/"results.json").is_file():
        data=read("lab/results.json")
        try:
            copied=read("reviewed-copy/"+INPUT)
            files=project["inventory"](mode,root/"reviewed-copy")
            manifest=read("reviewed-index.json")
            check(copied==design and before["source_sha256"]==files and
                  manifest==decode(project["encoded"](mode,files)) and
                  sha256(project["encoded"](mode,files)).hexdigest()==seen["reviewed-index.json"]==before["change_sha256"],
                  "input design or pinned copy changed")
            check(data["operation"]==supervisor["axis_mode"]==worker["axis_mode"]==mode and
                  data["requested_lead_mm_rev"] is None and data["engineering_release"] is False
                  and data["manual_drag_verified"] is False and data["rotary"]["revision"]==design["revision"],
                  "capture operation or revision mismatch")
            project["check_output"](root,mode,data,files)
            trace=data["rotary"]["records"]
            raw_trace(trace,events)
            check(all(row["ok"] is True and row["pending"]==0 for row in select("rebuild")) and
                  select("rebuild") and all(row["e"]==0 for stage in ("open","rotary_edit") for row in select(stage)),
                  "open or rebuild failed")
            writes=select("save")+select("axis_save_edit")
            check([x["file"] for x in writes]==(["Anchor.SLDPRT","LeverA.SLDPRT","LeverB.SLDPRT",
                  "Pivot.SLDASM","Pivot.SLDASM"] if issue else []) and
                  all(x["ok"] is True and x["e"]==x["w"]==0 for x in writes), "unexpected or failed save")
            if issue:
                check(select("axis_save_edit")[0]["original"]==data["rotary"]["previous"]["Pivot.SLDASM"],
                      "prior assembly hash mismatch")
            else:
                check(not any(select(k) for k in ("new_doc","rotary_edit","axis_property","save_request")),
                      "mutation in read-only operation")
            result.update(records(design,reference,trace,issue),functional_status="PASS",
                          output_sha256=data["sha256"],previous_sha256=data["rotary"]["previous"])
        except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:
            result.update(functional_status="FAIL",functional_issue=str(exc))
    elif worker.get("operation_error"):
        result.update(functional_status="FAIL",functional_issue=worker.get("failed_stage","native operation"))
    else:
        result.update(functional_issue="missing results.json")

    try:
        for key in ("owner","ready","modules-startup","modules-pre_shutdown","modules-pre_close"):
            read("lab/"+key+".json")
        required={"no_incident","no_cad","same_settings","unregistered","unchanged","no_session",
                  "source_unchanged","copy_unchanged","approval_unchanged"}
        checks=after["checks"]
        check(required<=checks.keys() and all(v is True for v in checks.values()) and
              before["registered"] is False and not errors and supervisor["job_empty"] is True and
              supervisor["sw_exit_code"]==worker["sw_exit_code"]==0 and
              supervisor["template_sha256"]==worker["template_sha256"]==before["hashes"][2:],
              "host exit, settings, process or event checks failed")
        tools["close_audit"](root,supervisor,worker)
        receipt=read("checked.json")
        check(receipt["native_examples_verified"] is True and receipt["engineering_release"] is False
              and receipt["manual_drag_verified"] is False and
              receipt["evidence_sha256"]==seen["lab/results.json"], "missing or inconsistent strict receipt")
        result.update(host_status="PASS",strict_receipt=True)
    except (ValueError,KeyError,TypeError,IndexError,OSError) as exc:
        failed=any(d.get("sw_exit_code") not in (None,0) or d.get("error") for d in (worker,supervisor))
        result.update(host_status="FAIL" if failed or isinstance(exc,Fault) else "UNVERIFIED",host_issue=str(exc))
    # The original supervisor's UNVERIFIED/3 stays visible even for a clean local component.
    result["status"]="FAIL" if "FAIL" in (result["functional_status"],result["host_status"]) else "UNVERIFIED"
    result["reason"]="native_record_failure" if result["status"]=="FAIL" else "limited_native_evidence"
    return result

