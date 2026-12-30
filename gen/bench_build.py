"""How long an AI needs to build a plant: about 2,000 operations on a new project, one by one or in batches (developer tool).

    python3 gen/bench_build.py one FOLDER       each step its own operation (what an AI did up to 0.17.2)
    python3 gen/bench_build.py batch FOLDER     the same steps in operations `batch` of 400
    python3 gen/bench_build.py same A B         are the models of two builds the same? (without who / when / how many saves)

The plant is made up: feed tanks with pump, motor, valves and instruments, joined by lines, with attributes, states, setpoints, alarms
and interlocks. FOLDER must not exist. Set OPENPNID_DB_DIR to keep the databases away from yours. `one` works on an older program too
(PYTHONPATH=/path/to/it), which is how a version is compared with the one before."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

STATES = ("OFF", "FILL", "HEAT", "RUN", "TURN", "STOP", "ESD")
ITEMS = (("TK", "Tank"), ("PU", "Pump"), ("MO", "Motor"), ("XV", "Inlet valve"), ("HV", "Suction valve"), ("CV", "Check valve"), ("HV", "Discharge valve"),
         ("FT", "Flow"), ("LT", "Level"), ("LS", "High-high level"), ("LS", "Low-low level"), ("TT", "Temperature"), ("PT", "Pressure"), ("HS", "Stop button"),
         ("HV", "Drain valve"), ("PI", "Local pressure"), ("TT", "Bearing temperature"))
REF_RE = re.compile(r"\$(\w+)\.(\w+)")


def plan(n_equipment: int = 13) -> list[dict]:
    s: list[dict] = []
    add = lambda op, _id=None, **p: s.append({"op": op, "params": p, **({"id": _id} if _id else {})})      # noqa: E731
    units = [f"{i:02d}0" for i in range(1, 7)]
    add("units_add", cells=[{"code": "20", "name": "Plant"}], units=[{"cell": "20", "code": u, "name": f"Unit {u}"} for u in units])
    add("states_add", states=[{"code": c, "name": c.title(), "sort": i} for i, c in enumerate(STATES, start=1)])
    add("cases_add", cases=[{"code": "NOM", "name": "Nominal"}])
    for e in range(1, n_equipment + 1):
        add("battery_limit_add", code=f"BL-IN{e}", name=f"Feed {e}", kind="process", direction="in")
        add("battery_limit_add", code=f"BL-OUT{e}", name=f"Product {e}", kind="process", direction="out")
        add("equipment_add", f"e{e}", unit="20" + units[(e - 1) % 6], name=f"Tank group {e}")
        for i, (cls, name) in enumerate(ITEMS):
            attrs = {"switch_function": "high-high" if "High" in name else "low-low"} if cls == "LS" else {"function": "emergency stop"} if cls == "HS" else None
            p = {"equipment": f"$e{e}.id", "class": cls, "name": name}
            if attrs:
                p["attrs"] = attrs
            if cls == "MO":
                p["drives"] = f"$e{e}_1.tag"
            add("item_add", f"e{e}_{i}", **p)
        t = lambda i: f"$e{e}_{i}.tag"      # noqa: E731, B023
        add("connect", **{"from": f"BL-IN{e}", "to": t(3)})
        add("connect", **{"from": t(3), "to": t(0) + ":inlet"})
        add("connect", **{"from": t(0) + ":outlet", "to": t(1) + ":suction"})
        add("connect", **{"from": t(1) + ":discharge", "to": f"BL-OUT{e}"})
        for i in (8, 9, 10, 11, 12):
            add("mount_by_role", item=t(i), host=t(0))
        for i, (cls, _name) in enumerate(ITEMS):
            for key, value in ((("power_rated", [4, "kW"]), ("efficiency_class", "IE3")) if cls == "MO" else (("design_pressure", [6, "bar(g)"]), ("design_temperature", [100, "°C"]))):
                add("attrs_set", tag=t(i), attrs={key: value})
        add("equipment_states_set", equipment=f"$e{e}.id", states=list(STATES))
        for i in (1, 3):
            for c in STATES:
                add("setpoint_set", tag=t(i), state=c, value=int(c in ("FILL", "HEAT", "RUN", "TURN")), uom="ONOFF")
        for i, kinds in ((7, ("LL", "L")), (8, ("L", "H")), (11, ("H", "HH")), (12, ("L", "H", "HH")), (16, ("H", "HH"))):
            for typ in kinds:
                for c in STATES[1:6]:
                    add("alarm_set", tag=t(i), state=c, type=typ, value={"LL": 1, "L": 2, "H": 8, "HH": 9}[typ])
        add("interlock_set", code=f"IL-{e:02d}", target=t(1), kind="interlock",
            groups=[[{"ref": t(10), "not": True}], [{"ref": t(13), "not": True}]])
    return s


def _fill(v, results):
    if isinstance(v, str):
        m = REF_RE.fullmatch(v)
        return results[m[1]][m[2]] if m else REF_RE.sub(lambda x: str(results[x[1]][x[2]]), v)
    if isinstance(v, dict):
        return {k: _fill(x, results) for k, x in v.items()}
    return [_fill(x, results) for x in v] if isinstance(v, list) else v


def new_project(folder: Path) -> None:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    for args, cwd in ((["new", folder.name, "--code", "BENCH", "--name", "Benchmark"], folder.parent), (["init"], folder)):
        subprocess.run([sys.executable, "-m", "openpnid", *args], cwd=cwd, env=env, check=True, capture_output=True)


def build(mode: str, folder: Path, steps: list[dict], size: int = 400) -> float:
    from openpnid import ops
    new_project(folder)
    results: dict = {}
    t0 = time.time()
    if mode == "one":
        for k, s in enumerate(steps, start=1):
            r = ops.run(folder, s["op"], _fill(s["params"], results), actor="engineer")
            if not r["ok"]:
                sys.exit(f"step {k}: {s['op']}: {r['error']}")
            if s.get("id"):
                results[s["id"]] = r["data"]
    else:
        for at in range(0, len(steps), size):
            here = {s.get("id") for s in steps[at:at + size]}
            part = []
            for s in steps[at:at + size]:                                       # what an earlier batch gave is filled in, the rest stays a reference
                text = json.dumps(s["params"])
                known = {k: v for k, v in results.items() if k not in here}
                params = json.loads(REF_RE.sub(lambda m: str(known[m[1]][m[2]]) if m[1] in known else m[0], text))      # noqa: B023
                part.append(dict(s, params=params))
            r = ops.run(folder, "batch", {"steps": part, "title": f"steps {at + 1}-{at + len(part)}"}, actor="engineer")
            if not r["ok"]:
                sys.exit(f"batch at {at}: {r['error']}")
            results.update({x["id"]: x["data"] for x in r["data"]["results"] if x.get("id")})
    return time.time() - t0


def content(folder: Path) -> dict:
    out = {}
    for f in sorted(folder.rglob("*_model.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        data.pop("_meta", None)
        out[f.name] = data
    return out


if __name__ == "__main__":
    if len(sys.argv) != (4 if sys.argv[1:2] == ["same"] else 3) or sys.argv[1] not in ("one", "batch", "same"):
        sys.exit(__doc__)
    if sys.argv[1] == "same":
        a, b = content(Path(sys.argv[2])), content(Path(sys.argv[3]))
        for name in sorted(set(a) | set(b)):
            print(f"{name}: {'the same' if a.get(name) == b.get(name) else 'DIFFERENT'}")
        sys.exit(0 if a == b else 1)
    todo = plan()
    print(f"{len(todo)} operations, {sys.argv[1]}: {build(sys.argv[1], Path(sys.argv[2]).resolve(), todo):.1f} s")
