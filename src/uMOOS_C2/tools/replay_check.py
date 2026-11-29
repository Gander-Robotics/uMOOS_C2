# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Check uMOOS_C2's placement against a recorded mission.

    python tools/replay_check.py <alog or log dir> [--origin LAT LON] [--live PORT] [--replay DBPORT]

Offline (default): every NODE_REPORT* carrying both X/Y and LAT/LON is
checked: the forward UTM of LAT/LON, from the mission origin, is compared to
the logged X/Y and the distribution is reported. The 95th percentile must be
within 1 m (the C++ crossfill tolerance; outliers come from reports pairing
NAV_X/Y and NAV_LAT/LONG from different instants). The origin is
read from the ._moos file beside the alog unless --origin is given.

--replay DBPORT: additionally publish the log's NODE_REPORT* and VIEW_*
lines into a running MOOSDB (fast, in order) so a uMOOS_C2 attached to that
DB shows the mission; with --live PORT, afterwards fetch /api/state from
uMOOS_C2 and compare each vehicle's x/y to the last logged position.
"""

import glob
import json
import math
import os
import sys
import time
import urllib.request

from pymoos2.core.MissionReader import MissionReader
from pymoos2.core.MOOSCommClient import MOOSCommClient
from pymoos2.dtos.contacts.NodeRecord import NodeRecord
from pymoos2.geodesy import LocalFrame


def find_alog(path):
    if os.path.isfile(path):
        return path
    matches = sorted(glob.glob(os.path.join(path, "*.alog")))
    if not matches:
        raise SystemExit(f"no .alog in {path}")
    return matches[0]


def find_origin(alog):
    for cand in glob.glob(os.path.join(os.path.dirname(alog), "*._moos")) + \
            glob.glob(os.path.join(os.path.dirname(alog), "*.moos")):
        mr = MissionReader(cand, "")
        lat = mr.get_value("LatOrigin", type=float)
        lon = mr.get_value("LongOrigin", type=float)
        if lat is not None and lon is not None:
            return lat, lon
    return None


def iter_alog(alog):
    with open(alog, errors="replace") as f:
        for line in f:
            if not line or line[0] in "%#\n":
                continue
            parts = line.split(None, 3)
            if len(parts) < 4:
                continue
            try:
                t = float(parts[0])
            except ValueError:
                continue
            yield t, parts[1], parts[2], parts[3].rstrip("\n")


def offline_check(alog, origin):
    g = LocalFrame(*origin)
    dists = []
    last = {}
    for _, var, _, val in iter_alog(alog):
        if not var.startswith("NODE_REPORT"):
            continue
        rec = NodeRecord.from_spec(val)
        if not (rec.has_xy() and rec.has_latlon()):
            continue
        x, y = g.to_xy(rec.lat, rec.lon)
        dists.append(math.hypot(x - rec.x, y - rec.y))
        last[rec.name] = (rec.x, rec.y, rec.lat, rec.lon)
    dists.sort()

    def pct(p):
        return round(dists[min(len(dists) - 1, int(p * len(dists)))], 3) if dists else 0.0
    stats = {"n": len(dists), "p50_m": pct(0.50), "p95_m": pct(0.95), "p99_m": pct(0.99),
             "max_m": round(dists[-1], 3) if dists else 0.0}
    return stats, last


def replay(alog, db_port, vars_prefixes=("NODE_REPORT", "VIEW_")):
    client = MOOSCommClient("localhost", db_port, "pReplay", comm_tick=50)
    client.start()
    if not client.wait_until_connected(5):
        raise SystemExit(f"cannot reach MOOSDB on {db_port}")
    count = 0
    for _, var, _, val in iter_alog(alog):
        if any(var.startswith(p) for p in vars_prefixes):
            client.notify(var, val)
            count += 1
            if count % 200 == 0:
                time.sleep(0.05)
    time.sleep(1.0)
    client.stop()
    return count


def live_compare(port, last, origin):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=5) as r:
        state = json.loads(r.read())
    g = LocalFrame(*origin)
    worst = 0.0
    for v in state.get("vehicles", []):
        ref = last.get(v["name"])
        if not ref:
            continue
        x, y = g.to_xy(ref[2], ref[3])
        worst = max(worst, math.hypot(v["x"] - x, v["y"] - y))
    return worst, len(state.get("vehicles", [])), len(state.get("geo", []))


def main(argv):
    if not argv:
        sys.stderr.write(__doc__)
        return 2
    alog = find_alog(argv[0])
    origin = None
    live = None
    db_port = None
    i = 1
    while i < len(argv):
        if argv[i] == "--origin":
            origin = (float(argv[i + 1]), float(argv[i + 2])); i += 3
        elif argv[i] == "--live":
            live = int(argv[i + 1]); i += 2
        elif argv[i] == "--replay":
            db_port = int(argv[i + 1]); i += 2
        else:
            i += 1
    if origin is None:
        origin = find_origin(alog)
    if origin is None:
        raise SystemExit("origin not found; pass --origin LAT LON")
    stats, last = offline_check(alog, origin)
    # The C++ crossfill is good to 1 m; pNodeReporter may also pair NAV_X/Y and
    # NAV_LAT/LONG from different instants, so judge by the 95th percentile.
    consistent = stats["p95_m"] <= 1.0 + 1e-6
    report = {"alog": alog, "origin": list(origin), "xy_vs_latlon": stats, "consistent": consistent}
    if not consistent:
        report["note"] = ("this mission's producer did not derive LAT/LON from X/Y with the UTM geodesy at this "
                          "origin; uMOOS_C2 (lat/lon first) will place vehicles up to max_m from where "
                          "pMarineViewer (x/y first) does. Set position_source = xy to match pMarineViewer.")
    if db_port:
        report["replayed"] = replay(alog, db_port)
    if live:
        w, nv, ng = live_compare(live, last, origin)
        report.update({"live_worst_m": round(w, 3), "live_vehicles": nv, "live_geo": ng,
                       "live_ok": w <= 1.0 + 1e-6})
    print(json.dumps(report, indent=2))
    return 0 if report.get("live_ok", True) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
