"""FIFO serial tracking over repeated synchronous pitches and empty-line changeovers."""
from ..solid.spec import require
from .checks import changeover, initial, interrupted_axes
from .quality import evaluate
from .spec import q


class Flow:
    def __init__(self,spec,ref,windows,audit):
        self.spec,self.req,self.plan=spec,spec["requirements"],spec["plan"]
        self.ref,self.windows,self.audit=ref,windows,audit
        self.period=ref["events"][-1]["at_s"]
        self.clock=q(0)
        self.pitches={}
        self.changes={}
        self.timeline=[]
        self.outlets={"OK":[],"NG":[]}
        self.lane_peak={"OK":0,"NG":0}
        self.serials={item["id"]:dict(batch=batch["id"],recipe=batch["recipe"],state="WAITING",
                                     history=[],readings={},decision=None,lane=None)
                      for batch in spec["batches"] for item in batch["parts"]}
        self.halt=None
        self.tooling=self.plan["tooling"]
        self.stations=self.req["stations"]
        self.exits=[]

    def _interruption(self,time,code,pending=False,**detail):
        contained=[]
        for name,row in self.serials.items():
            if row["state"]=="ACTIVE":
                row["state"]="QUARANTINED"
                contained.append(name)
        self.halt=dict(at_s=float(time),reason=code,quarantine=sorted(contained),automatic_restart=False)
        self.audit.add(code,"UNVERIFIED" if pending else "FAIL",at_s=float(time),**detail)
        self.halt["axes"]=interrupted_axes(self.ref,time-self.clock,self.audit)

    def _dispatch(self,time,name):
        record=self.serials[name]
        predicted,actual=record["decision"],self.plan["routes"][name]
        needed=self.req["recipes"][record["recipe"]]["channels"]
        if record["readings"].keys()!=needed.keys():
            self._interruption(time,"incomplete_inspection",True,part=name)
            return
        if predicted!=actual:
            self._interruption(time,"route_unconfirmed" if actual is None else "wrong_lane",actual is None,
                               part=name,expected=predicted,observed=actual)
            return
        lane=self.req["lanes"][actual]
        active=self.outlets[actual]=[(t,k) for t,k in self.outlets[actual] if t>time]
        if len(active)>=lane["capacity"]:
            self._interruption(time,"full_lane",part=name,lane=actual,occupants=[k for _,k in active])
            return
        active.append((time+q(lane["hold_s"]),name))
        self.lane_peak[actual]=max(self.lane_peak[actual],len(active))
        record.update(state="SORTED",lane=actual,exit_s=float(time))
        self.exits.append(dict(part=name,at_s=float(time),lane=actual,batch=record["batch"]))

    def _pitch(self,batch,step,recipe):
        number=step+1
        events=[]
        members={}
        for i,station in enumerate(self.stations):
            if not 0<=step-i<len(batch["parts"]):
                continue
            item=batch["parts"][step-i]
            name=item["id"]
            members[station["id"]]=name
            row=self.serials[name]
            require(len(row["history"])==i and row["state"]==("WAITING" if not i else "ACTIVE"),
                    "serial state mismatch")
            row["state"]="ACTIVE"
            row["history"].append(dict(pitch=number,station=station["id"],
                                       seated_s=float(self.clock+self.windows[self.req["index"][-1]][1])))
            for job in station["jobs"]:
                if job not in recipe["channels"]:
                    continue
                first,last=self.windows[job]
                delay,result=evaluate(recipe["channels"][job],item["readings"][job],last-first)
                # A stop at a boundary precedes a dispatch at the same instant.
                rank=0 if result["decision"]=="TRIP" else 1 if result["decision"]=="HOLD" else 2
                events.append((first+delay,rank,name,job,result))
            if i==len(self.stations)-1:
                events.append((self.windows[station["jobs"][-1]][1],3,name,"exit",None))
        event_row=self.pitches[batch["id"],number]=dict(members=members,start=self.clock,
                                                        stop_time=None,routed_at=None)
        departed=None
        for t,rank,name,job,result in sorted(events):
            now=self.clock+t
            row=self.serials[name]
            if result is None:
                self._dispatch(now,name)
                if not self.halt:
                    event_row["routed_at"]=t
                    departed=name
            else:
                row["readings"][job]=dict(result,absolute_s=float(now))
                if rank<2:
                    row["decision"]=result["decision"]
                elif row["readings"].keys()==recipe["channels"].keys():
                    row["decision"]="NG" if any(v["decision"]=="NG" for v in row["readings"].values()) else "OK"
                if rank<2:
                    self._interruption(now,result["reason"],rank==1,part=name,job=job)
            if self.halt:
                event_row["stop_time"]=t
                break
        duration=self.period if not self.halt else event_row["stop_time"]
        self.timeline.append(dict(batch=batch["id"],pitch=number,start_s=float(self.clock),
                                  end_s=float(self.clock+duration),stations=members,dispatched=departed,
                                  halted=bool(self.halt)))
        self.clock+=duration

    def _change(self,batch,recipe):
        trace=self.plan["changeovers"][batch["id"]]
        # The first maintenance access must follow any residual tool reservation.
        residual=max([q(0)]+[self.windows[h["last"]][1]+q(h["tail_s"])-self.period
                             for item in self.req["resources"].values() for h in item["holds"]])
        clear=max([q(0)]+[t-self.clock for lane in self.outlets.values() for t,part in lane])
        result,duration=changeover(self.ref,trace,self.tooling,recipe["tools"],residual,clear)
        self.changes[batch["id"]]=dict(result,at_s=float(self.clock))
        self.clock+=duration
        if result["status"]!="PASS":
            for issue in result["issues"]:
                self.audit.add("changeover",issue["status"],batch=batch["id"],issue=issue)
            return False
        self.tooling=result["measured_tools"]
        return True

    def run(self):
        for index,batch in enumerate(self.spec["batches"]):
            recipe=self.req["recipes"][batch["recipe"]]
            if not index:
                initial(self.tooling,recipe["tools"],self.audit)
                if self.audit.issues:
                    return
            elif not self._change(batch,recipe):
                return
            for step in range(len(batch["parts"])+len(self.stations)-1):
                self._pitch(batch,step,recipe)
                if self.halt:
                    return
            require(not any(row["state"]=="ACTIVE" for row in self.serials.values()),"failed to drain line")

    def summary(self):
        waiting=sorted(k for k,row in self.serials.items() if row["state"]=="WAITING")
        contained=sorted(k for k,row in self.serials.items() if row["state"]=="QUARANTINED")
        counts={kind:sum(row["lane"]==kind for row in self.exits) for kind in self.outlets}
        require(len(waiting)+len(contained)+sum(counts.values())==len(self.serials),"lost serial number")
        complete=not (waiting or contained or self.halt)
        return dict(complete=complete,total=len(self.serials),waiting=waiting,quarantine=contained,
                    counts=counts,conserved=True,period_s=float(self.period),elapsed_s=float(self.clock),
                    nominal_units_h=float(3600/self.period) if self.timeline else None,
                    lot_good_units_h=float(3600*counts["OK"]/self.clock) if complete else None,
                    timeline=self.timeline,serials=self.serials,exits=self.exits,halt=self.halt,
                    lane_peak=self.lane_peak,changeovers=self.changes)

