# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Time histories of MOOS variables for the uGraphViz panel.

A series is one numeric stream: a MOOS variable, optionally a key=value
field pulled out of a string variable, optionally restricted to one
community (NODE_REPORT.SPD@abe). The store keeps a bounded window of
(time, value) per series, buckets the oldest half to min/max pairs when
a series grows past its point cap so spikes survive, hands browsers a
decimated snapshot when they open the panel, and streams new points in
the frames after that. It can save itself to a file and reload what is
still inside the retention window, so a restart does not lose the plot.
"""

import json
import os
import re
import tempfile
import time
from array import array
from bisect import bisect_left

from umoos_c2.tracked import Tracked, resolve


class Series:
    __slots__ = ("key", "tracked", "var", "t", "v", "pending", "count")

    def __init__(self, tracked):
        self.tracked = tracked
        self.var = tracked.var
        self.key = tracked.key()
        self.t = array("d")
        self.v = array("d")
        self.pending = []
        self.count = 0

    def add(self, t, v):
        if self.t and t < self.t[-1]:
            return False                       # out of order: keep the axis monotonic
        self.t.append(t)
        self.v.append(v)
        self.pending.append((round(t, 3), round(v, 6)))
        self.count += 1
        return True

    def trim(self, oldest):
        n = bisect_left(self.t, oldest)
        if n:
            del self.t[:n]
            del self.v[:n]

    def compact(self, max_points):
        """Past the cap: the oldest half is reduced 2:1 by keeping each 4-point
        bucket's min and max, in time order. Recent data stays raw."""
        n = len(self.t)
        if n <= max_points:
            return
        half = n // 2
        nt, nv = array("d"), array("d")
        for i in range(0, half, 4):
            ts, vs = self.t[i:min(i + 4, half)], self.v[i:min(i + 4, half)]
            if len(ts) <= 2:
                nt.extend(ts)
                nv.extend(vs)
                continue
            imin = min(range(len(vs)), key=vs.__getitem__)
            imax = max(range(len(vs)), key=vs.__getitem__)
            for j in sorted({imin, imax}):
                nt.append(ts[j])
                nv.append(vs[j])
        nt.extend(self.t[half:])
        nv.extend(self.v[half:])
        self.t, self.v = nt, nv

    def snapshot(self, max_points):
        """(t, v) lists for the browser, at most max_points, min/max per bucket."""
        n = len(self.t)
        if n <= max_points:
            return [round(x, 3) for x in self.t], [round(x, 6) for x in self.v]
        buckets = max(1, max_points // 2)
        size = n / buckets
        ot, ov = [], []
        for b in range(buckets):
            i0 = int(b * size)
            i1 = max(i0 + 1, int((b + 1) * size))
            seg_t, seg_v = self.t[i0:i1], self.v[i0:i1]
            imin = min(range(len(seg_v)), key=seg_v.__getitem__)
            imax = max(range(len(seg_v)), key=seg_v.__getitem__)
            for j in sorted({imin, imax}):
                ot.append(round(seg_t[j], 3))
                ov.append(round(seg_v[j], 6))
        return ot, ov

    def drain(self):
        p = self.pending
        self.pending = []
        return p

    def to_dict(self):
        return {"key": self.key, **self.tracked.to_dict(), "points": len(self.t), "count": self.count}


class HistoryStore:
    def __init__(self, retention_s=1800.0, max_points=5000):
        self.retention = float(retention_s)
        self.max_points = int(max_points)
        self.series = {}          # key -> Series
        self.by_var = {}          # var -> [Series]
        self.last_tick = 0.0

    def add(self, tracked):
        """Add a series for a Tracked descriptor; returns the Series (existing when already added)."""
        if tracked is None:
            return None
        key = tracked.key()
        s = self.series.get(key)
        if s is None:
            s = Series(tracked)
            self.series[key] = s
            self.by_var.setdefault(tracked.var, []).append(s)
        return s

    def vars(self):
        return set(self.by_var)

    def ingest(self, msg, active_vname=""):
        hit = False
        for s in self.by_var.get(msg.name, ()):
            val = resolve(s.tracked, msg, active_vname)
            if isinstance(val, float):             # graphs plot numbers only
                s.add(msg.time, val)
                hit = True
        return hit

    def tick(self, now):
        """Housekeeping, cheap enough to call once a second."""
        if now - self.last_tick < 5.0:
            return
        self.last_tick = now
        oldest = now - self.retention
        for s in self.series.values():
            s.trim(oldest)
            s.compact(self.max_points)

    def drain_frame(self):
        out = {}
        for key, s in self.series.items():
            p = s.drain()
            if p:
                out[key] = {"t": [x[0] for x in p], "v": [x[1] for x in p]}
        return out

    def snapshot(self, max_points=2000, keys=None):
        out = {}
        for key, s in self.series.items():
            if keys is not None and key not in keys:
                continue
            t, v = s.snapshot(max_points)
            out[key] = {"t": t, "v": v}
        return out

    # --- persistence (a scratch file, e.g. under /tmp) ---

    def save(self, path):
        data = {"saved_at": time.time(), "retention": self.retention,
                "series": {k: {**s.tracked.to_dict(), "t": list(s.t), "v": list(s.v)} for k, s in self.series.items()}}
        d = os.path.dirname(path) or "."
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".hist", dir=d)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)

    def load(self, path, now):
        """Restore points still inside the retention window. Returns points loaded."""
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            return 0
        oldest = now - self.retention
        loaded = 0
        for key, d in (data.get("series") or {}).items():
            s = self.add(Tracked.from_dict(d))
            if s is None:
                continue
            for t, v in zip(d.get("t", []), d.get("v", [])):
                if t >= oldest and (not s.t or t >= s.t[-1]):
                    s.t.append(float(t))
                    s.v.append(float(v))
                    loaded += 1
        return loaded
