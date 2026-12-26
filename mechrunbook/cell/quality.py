"""Guard-banded channel decisions on one serial number at one work station."""
from .spec import q, signed


def gauge(value,channel):
    low,high=signed(channel["low_mm"]),signed(channel["high_mm"])
    error=q(channel["uncertainty_mm"])
    if value+error<low or value-error>high:
        return "NG","size_outside_window"
    if value-error<low or value+error>high:
        return "HOLD","size_uncertainty"
    return "OK",None


def evaluate(channel,reading,duration):
    def result(time,state,reason,**details):
        return min(time,duration),dict(decision=state,reason=reason,**details)
    if reading is None:
        return result(duration,"HOLD","missing_reading")
    if channel["type"]=="measure":
        return result(duration,*gauge(signed(reading),channel),value_mm=reading)
    force_limit=q(channel["max_force_N"])
    error=q(channel["force_uncertainty_N"])
    gap=q(channel["max_gap_s"])
    work=peak=q(0)
    old=None
    for i,(time,position,force) in enumerate(reading):
        t,x,f=q(time),q(position),q(force)
        detail=dict(sample=i,at_s=time,force_N=force,position_mm=position)
        if t>duration:
            return result(duration,"HOLD","sample_outside_job",**detail)
        if old is None:
            if t!=0 or x>q(channel["uncertainty_mm"]):
                return result(t,"HOLD","missing_origin",**detail)
        else:
            a,b,c=old
            if t-a>gap:
                return result(a+gap,"HOLD","sample_gap",**detail)
            if x<b:
                return result(t,"TRIP","reverse_displacement",**detail)
            work+=(x-b)*(f+c)/2000
        if f>force_limit:
            return result(t,"TRIP","overforce",**detail)
        if f+error>force_limit:
            return result(t,"HOLD","force_uncertainty",**detail)
        peak=max(peak,f)
        old=t,x,f
    if old[0]!=duration:
        return result(min(duration,old[0]+gap),"HOLD","missing_final_sample")
    evidence=dict(samples=len(reading),sample_peak_N=float(peak),position_mm=float(old[1]),
                  trapezoid_work_J=float(work))
    minimum=q(channel["min_peak_N"])
    if peak+error<minimum:
        return result(duration,"NG","insufficient_peak",**evidence)
    if peak-error<minimum:
        return result(duration,"HOLD","peak_uncertainty",**evidence)
    return result(duration,*gauge(old[1],channel),**evidence)


def qualify(tool,nominal):
    if tool is None:
        return "UNVERIFIED","unidentified_tool"
    if tool["part"]!=nominal["part"]:
        return "FAIL","tool_identity"
    if tool["offset_mm"] is None or tool["uncertainty_mm"] is None:
        return "UNVERIFIED","tool_check_missing"
    delta=abs(signed(tool["offset_mm"])-signed(nominal["offset_mm"]))
    tol=q(nominal["tolerance_mm"])
    if delta>tol:
        return "FAIL","tool_offset"
    if delta+q(tool["uncertainty_mm"])>tol:
        return "UNVERIFIED","tool_uncertainty"
    return "PASS",None

