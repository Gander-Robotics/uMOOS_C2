# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Survey shapes: points, seglists, polygons and circles the operator lays
out on the map. Kept in uMOOS_C2 only, never posted. Vertices are lat/lon;
the browser turns them into local x/y, MOOS specs, CSV or GeoJSON for the
operator to copy.

One store per app, shared by every browser. Commands (type "survey"):

    op=add     kind, pts [[lat, lon], ...], radius (circle), label, color
    op=set     id and any of pts, radius, label, color, hidden
    op=delete  id
    op=clear
    op=origin  lat, lon (survey mode only; a mission's origin is fixed)
"""

import math
import re

KINDS = {"point": (1, 1), "seglist": (2, None), "polygon": (3, None), "circle": (1, 1)}
COLORS = ("yellow", "orange", "cyan", "magenta", "lime", "white", "pink", "dodger_blue")
MAX_VERTICES = 10000
LABEL_RE = re.compile(r"[^A-Za-z0-9_.\-]")


def letters(n):
    """0 -> A, 25 -> Z, 26 -> AA, as geoview labels polygons."""
    out = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def clean_label(text):
    """Labels go into MOOS specs: no , = : { } # or spaces."""
    return LABEL_RE.sub("_", str(text).strip())[:40]


def _pts(raw, kind):
    if not isinstance(raw, list):
        raise ValueError("pts must be a list of [lat, lon]")
    lo, hi = KINDS[kind]
    if len(raw) < lo or (hi and len(raw) > hi) or len(raw) > MAX_VERTICES:
        raise ValueError(f"a {kind} takes {lo}{'' if hi == lo else ('+' if not hi else f'-{hi}')} vertices, got {len(raw)}")
    out = []
    for p in raw:
        try:
            lat, lon = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            raise ValueError(f"bad vertex {p!r}")
        if not (math.isfinite(lat) and math.isfinite(lon) and abs(lat) <= 90 and abs(lon) <= 180):
            raise ValueError(f"vertex out of range {p!r}")
        out.append([lat, lon])
    return out


def _radius(raw):
    try:
        r = float(raw)
    except (TypeError, ValueError):
        raise ValueError("radius must be a number")
    if not (math.isfinite(r) and r > 0):
        raise ValueError("radius must be above 0")
    return r


class SurveyStore:
    def __init__(self, origin=None, origin_fixed=False):
        self.origin = origin                  # (lat, lon) or None
        self.origin_fixed = origin_fixed
        self.shapes = {}
        self.rev = 0
        self._next = 1
        self._labels = 0

    def _new_label(self):
        used = {s["label"] for s in self.shapes.values()}
        while True:
            label = letters(self._labels)
            self._labels += 1
            if label not in used:
                return label

    def apply(self, cmd):
        """Returns an error string, or "" when the store changed."""
        op = cmd.get("op")
        try:
            if op == "add":
                kind = cmd.get("kind")
                if kind not in KINDS:
                    return f"unknown kind {kind!r}"
                sid = f"s{self._next}"
                self._next += 1
                shape = {"id": sid, "kind": kind, "pts": _pts(cmd.get("pts"), kind),
                         "label": clean_label(cmd.get("label") or "") or self._new_label(),
                         "color": str(cmd.get("color") or COLORS[(self._next - 2) % len(COLORS)])[:32],
                         "hidden": False}
                if kind == "circle":
                    shape["radius"] = _radius(cmd.get("radius"))
                self.shapes[sid] = shape
            elif op == "set":
                shape = self.shapes.get(cmd.get("id"))
                if shape is None:
                    return f"no shape {cmd.get('id')!r}"
                new = dict(shape)
                if "pts" in cmd:
                    new["pts"] = _pts(cmd["pts"], shape["kind"])
                if "radius" in cmd and shape["kind"] == "circle":
                    new["radius"] = _radius(cmd["radius"])
                if "label" in cmd:
                    new["label"] = clean_label(cmd["label"]) or shape["label"]
                if "color" in cmd:
                    new["color"] = str(cmd["color"])[:32] or shape["color"]
                if "hidden" in cmd:
                    new["hidden"] = bool(cmd["hidden"])
                self.shapes[shape["id"]] = new
            elif op == "delete":
                if self.shapes.pop(cmd.get("id"), None) is None:
                    return f"no shape {cmd.get('id')!r}"
            elif op == "clear":
                self.shapes.clear()
                self._labels = 0
            elif op == "origin":
                if self.origin_fixed:
                    return "the mission's origin is fixed"
                self.origin = (_pts([[cmd.get("lat"), cmd.get("lon")]], "point")[0])
                self.origin = (self.origin[0], self.origin[1])
            else:
                return f"unknown survey op {op!r}"
        except ValueError as e:
            return str(e)
        self.rev += 1
        return ""

    def to_dict(self):
        return {"type": "survey", "rev": self.rev,
                "origin": {"lat": self.origin[0], "lon": self.origin[1]} if self.origin else None,
                "origin_fixed": self.origin_fixed,
                "shapes": list(self.shapes.values())}
