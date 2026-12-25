"""Counterfactual stop and isolation records. Never execute machine commands."""
from .replay import Replay, snapshot, verdict


class Recovery:
    def __init__(self, req, fault):
        self.req = req
        self.fault = fault
        self.t = fault["at_s"]
        self.open = fault["kind"] == "guard_open"
        self.in_service = self.serviced = self.cleared = self.reset = False
        self.failed, self.pending, self.events = [], [], []
        self.energy = {k:dict(isolated=False, draining=False, verified=False, residual_J=e["initial_J"])
                       for k, e in req["energies"].items()}
        self.prefix = Replay(req, trace=False)
        self.prefix.run(self.t)
        self.coast = {}
        self.stop_time = None
        self.stop_positions = {}

    def issue(self, name):
        self.failed.append(name)

    def axes(self):
        x, v = self.prefix.position.copy(), {}
        for key, item in self.coast.items():
            dt = min(self.t-self.fault["at_s"], item["delay"]+item["duration"])
            free = min(dt, item["delay"])
            remaining = 1-(dt-free)/item["duration"]
            v[key] = item["speed"]*remaining
            x[key] += item["speed"]*(free+(dt-free)*(1+remaining)/2)
        return snapshot(x, v)

    def mode(self):
        if self.failed or self.pending:
            return "BLOCKED"
        if self.reset:
            return "READY"
        if self.in_service:
            return "SERVICE"
        if self.t < self.stop_time:
            return "STOPPING"
        return "HALTED"

    def record(self, op, **detail):
        energy = {key:dict(row, residual_J=float(row["residual_J"])) for key, row in self.energy.items()}
        self.events.append(dict(at_s=float(self.t), op=op, mode=self.mode(), axes=self.axes(),
                                guard_open=self.open, energy=energy, fault_latched=not self.reset,
                                failed=list(self.failed), pending=list(self.pending), **detail))

    def inject(self):
        if self.prefix.failed or self.prefix.pending:
            self.pending.append("fault.prefix_blocked")
            return
        if not self.prefix.velocity:
            self.issue("fault.no_axis_in_motion")
        for key, velocity in self.prefix.velocity.items():
            axis = self.req["axes"][key]
            dt, delay = axis["stop_s"], axis["delay_s"]
            x = self.prefix.position[key] + velocity*(delay+dt/2)
            self.coast[key] = dict(duration=dt, delay=delay, speed=velocity)
            self.stop_positions[key] = float(x)
            if not axis["min_mm"] <= x <= axis["max_mm"]:
                self.issue("fault.travel."+key)
            if delay+dt > self.req["limits"]["max_stop_s"]:
                self.issue("fault.stop_time."+key)
        self.stop_time = self.t + max((a["duration"]+a["delay"] for a in self.coast.values()), default=0)
        self.record(self.fault["kind"], interrupted=list(self.prefix.active))

    def advance(self, now):
        # Stop boundaries precede an action at the same instant.
        times = {key:self.fault["at_s"]+a["duration"]+a["delay"] for key,a in self.coast.items()}
        for boundary in sorted(set(times.values())):
            if self.t < boundary <= now:
                self.t = boundary
                self.record("stopped" if boundary == self.stop_time else "axis_stopped",
                            stopped_axes=[name for name in sorted(times) if times[name] == boundary])
        dt = now-self.t
        for key, value in self.energy.items():
            if value["draining"]:
                value["residual_J"] = max(0, value["residual_J"]-self.req["energies"][key]["drain_W"]*dt)
        self.t = now

    def energy_action(self, row):
        op, key = row["op"], row["energy"]
        state, spec = self.energy[key], self.req["energies"][key]
        if self.in_service or self.cleared:
            self.issue(op+".unsafe_state")
        elif op == "isolate":
            if self.serviced or state["isolated"]:
                self.issue("isolate.sequence."+key)
            else:
                state["isolated"] = True
        elif not state["isolated"]:
            self.issue(op+".not_isolated."+key)
        elif op == "drain":
            if state["draining"]:
                self.issue("drain.duplicate."+key)
            else:
                state["draining"] = True
        elif op == "verify":
            measured = row["measured_J"]
            if not state["draining"] or state["residual_J"] > spec["limit_J"]:
                self.issue("verify.residual."+key)
            if measured is None:
                self.pending.append("verify.missing."+key)
            elif measured > spec["limit_J"]:
                self.issue("verify.measured."+key)
            if not self.failed and not self.pending:
                state["verified"] = True
        elif self.open or not self.serviced or not state["verified"]:
            self.issue("restore.sequence."+key)
        else:
            state.update(isolated=False, draining=False, verified=False, residual_J=spec["initial_J"])

    def act(self, row):
        op = row["op"]
        if op == "start":
            self.issue("start.restart_forbidden")
        elif self.reset:
            self.issue("reset.must_end_trace")
        elif self.t < self.stop_time:
            self.issue(op+".still_moving")
        elif "energy" in row:
            self.energy_action(row)
        elif op == "open_guard":
            if self.open or self.cleared or self.serviced:
                self.issue("open_guard.sequence")
            elif not all(a["isolated"] and a["verified"] for a in self.energy.values()):
                self.issue("open_guard.energy_unverified")
            else:
                self.open = True
        elif op == "service":
            if not self.open or self.in_service or self.serviced:
                self.issue("service.guard_or_sequence")
            for key, item in self.energy.items():
                if not (item["isolated"] and item["verified"]):
                    self.issue("service.unverified."+key)
            if not self.failed:
                self.in_service = True
        elif op == "leave":
            if not self.in_service:
                self.issue("leave.no_service")
            else:
                self.in_service, self.serviced = False, True
        elif op == "close_guard":
            if not self.open or self.in_service:
                self.issue("close_guard.sequence")
            else:
                self.open = False
        elif op == "clear":
            if not self.serviced or self.open or self.cleared or any(a["isolated"] for a in self.energy.values()):
                self.issue("clear.sequence")
            else:
                self.cleared = True
        elif op == "reset":
            if not self.cleared or not row["manual"]:
                self.issue("reset.manual_or_sequence")
            else:
                self.reset = True
        detail = {}
        if "energy" in row:
            detail["source"] = row["energy"]
        if op == "verify":
            detail["measured_J"] = float(row["measured_J"]) if row["measured_J"] is not None else None
        if op == "reset":
            detail["manual"] = row["manual"]
        self.record(op, **detail)

    def run(self):
        self.inject()
        for row in self.fault["actions"]:
            if self.failed or self.pending:
                break
            self.advance(row["at_s"])
            self.act(row)
        if not self.failed and not self.pending and not self.reset:
            self.issue("reset.missing")
        return dict(screening_status=verdict(self.failed, self.pending), failed=self.failed, pending=self.pending,
                    kind=self.fault["kind"], events=self.events, ending=self.mode(),
                    stopped_at_s=float(self.stop_time) if self.stop_time is not None else None,
                    stop_positions_mm=self.stop_positions, service_completed=self.serviced, manual_reset=self.reset,
                    automatic_restart=False, production_resumed=False)
