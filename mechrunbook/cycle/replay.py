"""Deterministic half-open work intervals, exact continuations and interlocks."""
from fractions import Fraction


def verdict(failed, pending):
    return "FAIL" if failed else "UNVERIFIED" if pending else "PASS"


def snapshot(position, velocity):
    return {k:dict(position_mm=float(x), speed_mm_s=float(velocity.get(k, 0))) for k, x in position.items()}


class Replay:
    def __init__(self, req, trace):
        self.req = req
        self.trace = trace
        self.position = {k:axis["home_mm"] for k, axis in req["axes"].items()}
        self.velocity = {}
        self.sensors = dict(req["sensors"])
        self.active = {}
        self.completed = []
        self.moved = set()
        self.failed, self.pending, self.events = [], [], []
        self.mode = "IDLE"
        self.t = self.power = self.air = Fraction()
        self.peak_power = self.peak_air = self.work = self.volume = Fraction()

    def record(self, op, **detail):
        if self.failed or self.pending:
            self.mode = "BLOCKED"
        if self.trace:
            self.events.append(dict(at_s=float(self.t), op=op, mode=self.mode,
                                    axes=snapshot(self.position, self.velocity), sensors=dict(self.sensors),
                                    active=list(self.active), power_W=float(self.power), air_NL_min=float(self.air),
                                    failed=list(self.failed), pending=list(self.pending), **detail))

    def advance(self, until):
        while True:
            finish = min((row["until"] for row in self.active.values()), default=None)
            now = min(until, finish) if finish is not None else until
            dt = now-self.t
            self.work += self.power*dt
            self.volume += self.air*dt/60
            for key, speed in self.velocity.items():
                self.position[key] += dt*speed
            self.t = now
            if finish is None or finish > until:
                return
            done = [name for name, row in self.active.items() if row["until"] == now]
            for name in done:
                job = self.active.pop(name)
                self.power -= job["power"]
                self.air -= job["air"]
                if job["axis"] is not None:
                    self.velocity.pop(job["axis"])
                self.completed.append(name)
            self.record("finish", ids=done)

    def permit(self, name, requires):
        for sensor, value in requires.items():
            actual = self.sensors[sensor]
            if actual is None:
                self.pending.append(name+".unknown."+sensor)
            elif actual != value:
                self.failed.append(name+".permit."+sensor)

    def begin(self, row):
        name = row["id"]
        self.permit(name, row["requires"])
        for key in row["after"]:
            if key not in self.completed:
                self.failed.append(name+".predecessor."+key)
        zones = {z.casefold() for z in row["zones"]}
        for other, job in self.active.items():
            if job["zones"] & zones:
                self.failed.append(name+".zone."+other)
        axis = row.get("axis")
        if axis is not None:
            spec = self.req["axes"][axis]
            delta = row["target_mm"]-self.position[axis]
            speed = row["speed_mm_s"]
            checks = dict(busy=axis not in self.velocity,
                          travel=spec["min_mm"] <= row["target_mm"] <= spec["max_mm"],
                          speed=speed <= spec["max_speed_mm_s"], load=row["load_N"] <= spec["max_load_N"],
                          zero_travel=delta != 0)
            self.failed.extend(name+"."+k for k, passed in checks.items() if not passed)
            duration = abs(delta)/speed
            power, air = spec["power_W"], spec["air_NL_min"]
        else:
            duration, power, air = row["duration_s"], row["power_W"], row["air_NL_min"]
        needed_power = self.power+power
        needed_air = self.air+air
        if needed_power > self.req["limits"]["max_power_W"]:
            self.failed.append(name+".power")
        if needed_air > self.req["limits"]["max_air_NL_min"]:
            self.failed.append(name+".air")
        accepted = not self.failed and not self.pending
        if accepted:
            self.active[name] = dict(until=self.t+duration, requires=row["requires"], zones=zones,
                                     axis=axis, power=power, air=air)
            if axis is not None:
                self.velocity[axis] = speed if delta > 0 else -speed
                self.moved.add(axis)
            self.power, self.air = needed_power, needed_air
            self.peak_power = max(self.peak_power, self.power)
            self.peak_air = max(self.peak_air, self.air)
        self.record(row["op"], id=name, axis=axis, accepted=accepted, duration_s=float(duration),
                    demand_W=float(needed_power), demand_NL_min=float(needed_air),
                    target_mm=float(row["target_mm"]) if axis else None)

    def end(self):
        if self.active:
            self.failed.append("end.unfinished")
        if self.t > self.req["limits"]["cycle_s"]:
            self.failed.append("end.cycle_time")
        for name, axis in self.req["axes"].items():
            if name not in self.moved:
                self.failed.append("end.unused."+name)
            if self.position[name] != axis["end_mm"]:
                self.failed.append("end.position."+name)
        for sensor, initial in self.req["sensors"].items():
            if initial is None or self.sensors[sensor] is None:
                self.pending.append("end.unknown."+sensor)
            elif initial != self.sensors[sensor]:
                self.failed.append("end.signal."+sensor)
        self.mode = "COMPLETE"
        self.record("end")

    def run(self, until=None):
        for row in self.req["events"]:
            if until is not None and row["at_s"] >= until:
                self.advance(until)
                return
            self.advance(row["at_s"])
            op = row["op"]
            if op == "start":
                self.mode = "RUNNING"
                self.record(op)
            elif op == "end":
                self.end()
            elif op == "signal":
                self.sensors[row["sensor"]] = row["value"]
                for name, job in self.active.items():
                    self.permit(name, job["requires"])
                self.record(op, sensor=row["sensor"], value=row["value"])
            else:
                self.begin(row)
            if self.failed or self.pending:
                return

    def summary(self):
        complete = self.mode == "COMPLETE"
        return dict(screening_status=verdict(self.failed, self.pending), failed=self.failed,
                    pending=self.pending, events=self.events, completed=self.completed, ending=self.mode,
                    elapsed_s=float(self.t), cycle_s=float(self.t) if complete else None,
                    cycle_margin_s=float(self.req["limits"]["cycle_s"]-self.t) if complete else None,
                    peak_power_W=float(self.peak_power), peak_air_NL_min=float(self.peak_air),
                    work_J=float(self.work), air_NL=float(self.volume), axes=snapshot(self.position, self.velocity))
