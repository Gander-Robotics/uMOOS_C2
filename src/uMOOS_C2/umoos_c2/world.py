# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
The live world uMOOS_C2 keeps on the MOOS thread: vehicles (from node
reports), geometry (from VIEW_* variables) and scoped variables.

Lat/lon is the source of truth. Geometry arrives in local x/y meters and is
converted once, on receipt, with the mission geodesy; the browser never
runs the inverse transform. Every object carries a monotonic revision so
frames can carry only what changed.
"""

import collections
import hashlib

from pymoos2.core.strutil import is_number
from pymoos2.dtos.contacts.NodeRecord import (
    NodeRecord, normalize_vehicle_type, default_vehicle_length,
)
from pymoos2.dtos.geometry import parse_view
from pymoos2.dtos.geometry.colors import to_css, parse_color, INVISIBLE
from pymoos2.dtos.geometry.planar import project_point

from umoos_c2.grids import parse_delta, parse_grid

# pMarineViewer drawing defaults per kind: edge color, edge px, vertex color,
# vertex px, fill color (None = unfilled), fill opacity, label color.
STYLE_DEFAULTS = {
    "polygon":     ("aqua", 1.0, "red", 2.0, None, 0.2, "white"),
    "seglist":     ("white", 1.0, "blue", 2.0, None, 0.2, "white"),
    "seglr":       ("white", 1.0, "blue", 2.0, None, 0.5, "white"),
    "point":       (None, 0.0, "red", 2.0, None, 0.0, "aqua_marine"),
    "vector":      ("yellow", 1.0, "white", 2.0, None, 0.0, "white"),
    "circle":      ("blue", 1.0, "blue", 2.0, None, 0.2, "white"),
    "oval":        ("blue", 1.0, "blue", 2.0, None, 0.2, "white"),
    "arrow":       ("blue", 1.0, "blue", 2.0, None, 0.2, "white"),
    "wedge":       ("aqua", 1.0, "aqua", 2.0, None, 0.2, "white"),
    "range_pulse": ("blue", 1.0, None, 0.0, "light_blue", 0.25, "white"),
    "comms_pulse": (None, 0.0, None, 0.0, "light_blue", 0.35, "white"),
    "marker":      ("black", 1.0, None, 0.0, None, 1.0, "white"),
    "textbox":     (None, 0.0, None, 0.0, None, 0.0, "white"),
}

MARKER_PRIMARY = {"gateway": "green", "efield": "black", "diamond": "orange",
                  "circle": "orange", "triangle": "red", "square": "blue", "kelp": "0,0.54,0.54"}
MARKER_SECONDARY = {"gateway": "black", "efield": "1.0,0.843,0.0"}


def _css(color, default=None):
    """MOOS color -> CSS, None for invisible/unset (falls back to default)."""
    if color:
        parsed = parse_color(color)
        if parsed == INVISIBLE:
            return None
        if parsed is not None:
            return to_css(parsed)
    if default is None:
        return None
    parsed = parse_color(default)
    return None if parsed in (None, INVISIBLE) else to_css(parsed)


# ---------------------------------------------------------------------------
# Vehicles
# ---------------------------------------------------------------------------

class Vehicle:
    __slots__ = ("name", "vtype", "raw_type", "length", "lat", "lon", "x", "y", "hdg", "spd",
                 "dep", "has_depth", "mode", "mode_aux", "allstop", "color", "group", "vsource",
                 "index", "thrust_reverse", "transparency", "report_time", "recv_time",
                 "first_time", "reports", "rev", "trail", "properties")

    def __init__(self, name, history_size):
        self.name = name
        self.vtype = "ship"
        self.raw_type = ""
        self.length = 0.0
        self.lat = self.lon = self.x = self.y = 0.0
        self.hdg = self.spd = self.dep = 0.0
        self.has_depth = False
        self.mode = self.mode_aux = self.allstop = ""
        self.color = self.group = self.vsource = ""
        self.index = 0
        self.thrust_reverse = False
        self.transparency = 1.0
        self.report_time = 0.0
        self.recv_time = 0.0
        self.first_time = 0.0
        self.reports = 0
        self.rev = 0
        self.trail = collections.deque(maxlen=history_size)
        self.properties = {}

    def age(self, now):
        return now - self.recv_time

    def to_dict(self, with_trail=False):
        d = {
            "name": self.name, "type": self.vtype, "raw_type": self.raw_type,
            "length": self.length, "lat": self.lat, "lon": self.lon, "x": self.x, "y": self.y,
            "hdg": self.hdg, "spd": self.spd, "dep": self.dep if self.has_depth else None,
            "mode": self.mode, "mode_aux": self.mode_aux, "allstop": self.allstop,
            "color": _css(self.color) if self.color else None, "group": self.group,
            "vsource": self.vsource, "index": self.index, "thrust_reverse": self.thrust_reverse,
            "opacity": self.transparency, "report_time": self.report_time,
            "recv_time": self.recv_time, "reports": self.reports, "rev": self.rev,
        }
        if self.properties:
            d["properties"] = dict(self.properties)
        if with_trail:
            d["trail"] = [[t, la, lo] for t, la, lo in self.trail]
        return d


class Ledger:
    """Vehicles by name, with stale handling and an active vehicle."""

    def __init__(self, geodesy, position_source="latlon", history_size=500):
        self.geodesy = geodesy
        self.position_source = position_source
        self.history_size = history_size
        self.vehicles = {}
        self.active_vname = ""
        self.changed = set()

    def process_report(self, spec, now):
        """
        Ingest a NODE_REPORT string. Returns (vehicle, warning). vehicle is
        None when the report is unusable; warning is None when nothing is wrong.
        """
        rec = NodeRecord.from_spec(spec)
        if not rec.name:
            return None, "node report without NAME"
        if not rec.has_latlon() and not rec.has_xy():
            return None, f"node report for {rec.name} has neither LAT/LON nor X/Y"
        if not rec.has("timestamp"):
            return None, f"node report for {rec.name} has no TIME"

        if rec.has_latlon() and rec.has_xy():
            if self.position_source == "xy":
                rec.set_latlon(*self.geodesy.to_latlon(rec.x, rec.y))
            else:
                rec.set_xy(*self.geodesy.to_xy(rec.lat, rec.lon))
        elif rec.has_latlon():
            rec.set_xy(*self.geodesy.to_xy(rec.lat, rec.lon))
        else:
            rec.set_latlon(*self.geodesy.to_latlon(rec.x, rec.y))

        warning = None
        v = self.vehicles.get(rec.name)
        if v is None:
            v = Vehicle(rec.name, self.history_size)
            v.first_time = now
            self.vehicles[rec.name] = v
            if not self.active_vname:
                self.active_vname = rec.name

        v.raw_type = rec.type
        v.vtype = normalize_vehicle_type(rec.type)
        if v.vtype in ("auv", "glider") and not rec.has("depth"):
            warning = f"{rec.name} is an underwater vehicle with no depth reported"
        v.length = rec.length if rec.has("length") and rec.length > 0 else default_vehicle_length(v.vtype)
        v.lat, v.lon, v.x, v.y = rec.lat, rec.lon, rec.x, rec.y
        v.hdg = rec.heading if rec.has("heading") else v.hdg
        v.spd = rec.speed if rec.has("speed") else v.spd
        v.has_depth = rec.has("depth")
        v.dep = rec.depth if v.has_depth else 0.0
        v.mode, v.mode_aux, v.allstop = rec.mode, rec.mode_aux, rec.allstop
        v.color, v.group, v.vsource = rec.color, rec.group, rec.vsource
        v.index = rec.index
        v.thrust_reverse = rec.thrust_mode_reverse
        v.transparency = rec.transparency if rec.has("transparency") else 1.0
        v.report_time = rec.timestamp
        v.recv_time = now
        v.reports += 1
        v.rev += 1
        v.properties = dict(rec.properties)
        v.trail.append((rec.timestamp, rec.lat, rec.lon))
        self.changed.add(rec.name)
        return v, warning

    def names(self):
        return sorted(self.vehicles)

    def get(self, name):
        return self.vehicles.get(name)

    def set_active(self, name):
        if name in self.vehicles:
            self.active_vname = name
            return True
        return False

    def active(self):
        return self.vehicles.get(self.active_vname)

    def closest(self, x, y):
        best, best_d = "", None
        for v in self.vehicles.values():
            d = (v.x - x) ** 2 + (v.y - y) ** 2
            if best_d is None or d < best_d:
                best, best_d = v.name, d
        return best

    def remove(self, name):
        if name in self.vehicles:
            del self.vehicles[name]
            self.changed.discard(name)
            if self.active_vname == name:
                names = self.names()
                self.active_vname = names[0] if names else ""
            return True
        return False

    def clear_trail(self, name):
        v = self.vehicles.get(name)
        if v:
            v.trail.clear()
            v.rev += 1
            self.changed.add(name)

    def stale_names(self, now, thresh):
        return [v.name for v in self.vehicles.values() if v.age(now) > thresh]

    def drain_changed(self):
        names = sorted(self.changed)
        self.changed.clear()
        return names


# ---------------------------------------------------------------------------
# Geometry
# ---------------------------------------------------------------------------

class GeoObject:
    __slots__ = ("id", "var", "kind", "community", "label", "dto", "rev", "spec", "recv_time")

    def __init__(self, oid, var, kind, community, label, dto, rev, spec, recv_time):
        self.id = oid
        self.var = var
        self.kind = kind
        self.community = community
        self.label = label
        self.dto = dto
        self.rev = rev
        self.spec = spec
        self.recv_time = recv_time


class GeoStore:
    """
    VIEW_* objects keyed by (community, kind, label). Unlabeled objects are
    keyed by a hash of their spec so identical reposts do not accumulate.
    """

    def __init__(self, geodesy):
        self.geodesy = geodesy
        self.objects = {}            # id -> GeoObject
        self._rev = 0
        self.upserts = {}            # id -> GeoObject (since last drain)
        self.removes = set()         # ids removed since last drain
        self.counts_by_kind = collections.Counter()

    def next_rev(self):
        self._rev += 1
        return self._rev

    @staticmethod
    def make_id(community, kind, label, spec):
        if label:
            key = f"{community}|{kind}|{label}"
        else:
            key = f"{community}|{kind}|#" + hashlib.sha1(spec.encode()).hexdigest()[:12]
        return key

    def add(self, var, spec, community, now):
        """Returns (status, obj_or_id, warning): status in upsert, remove, ignore."""
        dto = parse_grid(spec) if var == "VIEW_GRID" else parse_view(var, spec)
        if dto is None:
            return "ignore", None, f"unknown geometry variable {var}"
        kind = dto.KIND
        oid = self.make_id(community, kind, dto.label, spec)
        if not dto.active:
            removed = self._remove(oid)
            return ("remove" if removed else "ignore"), oid, None
        if not dto.valid():
            why = getattr(dto, "unsupported_format", "")
            msg = f"unsupported format '{why}' in {var}" if why else f"invalid {var} spec: {spec[:80]}"
            return "ignore", None, msg
        dto.stamp(now)
        obj = self.objects.get(oid)
        if obj is None:
            obj = GeoObject(oid, var, kind, community, dto.label, dto, self.next_rev(), spec, now)
            self.objects[oid] = obj
            self.counts_by_kind[kind] += 1
        else:
            obj.dto, obj.spec, obj.recv_time, obj.var = dto, spec, now, var
            obj.rev = self.next_rev()
        self.upserts[oid] = obj
        self.removes.discard(oid)
        return "upsert", obj, None

    def grid_delta(self, text, community, now):
        """Apply a VIEW_GRID_DELTA. False only when the text is malformed; an unknown grid is not an error."""
        parsed = parse_delta(text)
        if parsed is None:
            return False
        label, mode, updates = parsed
        oid = self.make_id(community, "grid", label, "")
        obj = self.objects.get(oid)
        if obj is not None and obj.dto.apply_delta(mode, updates):
            obj.recv_time = now
            obj.rev = self.next_rev()
            self.upserts[oid] = obj
            self.removes.discard(oid)
        return True

    def _remove(self, oid):
        obj = self.objects.pop(oid, None)
        if obj is None:
            return False
        self.counts_by_kind[obj.kind] -= 1
        self.upserts.pop(oid, None)
        self.removes.add(oid)
        return True

    def expire(self, now):
        gone = []
        for oid, obj in list(self.objects.items()):
            dto = obj.dto
            finished = getattr(dto, "finished", None)
            if (finished and finished(now)) or dto.expired(now):
                self._remove(oid)
                gone.append(oid)
        return gone

    def clear(self, vname=None, shape=None, stype=None):
        """
        PMV_CLEAR semantics done right: vname (community or 'all'), shape
        (kind or 'all'), stype (marker/point type substring) all narrow the set.
        """
        gone = []
        for oid, obj in list(self.objects.items()):
            if vname and vname != "all" and obj.community != vname:
                continue
            if shape and shape != "all" and obj.kind not in (shape, shape.rstrip("s")) and not obj.kind.startswith(shape):
                continue
            if stype:
                otype = getattr(obj.dto, "marker_type", "") or getattr(obj.dto, "type", "")
                pattern = stype.strip("*")
                if pattern and pattern not in otype:
                    continue
            self._remove(oid)
            gone.append(oid)
        return gone

    def remove_community(self, community):
        return self.clear(vname=community)

    def drain(self):
        ups = list(self.upserts.values())
        rems = sorted(self.removes)
        self.upserts.clear()
        self.removes.clear()
        return ups, rems

    def all(self):
        return list(self.objects.values())

    def communities(self):
        return sorted({o.community for o in self.objects.values()})


# ---------------------------------------------------------------------------
# Geometry -> browser dict (lat/lon, css styles)
# ---------------------------------------------------------------------------

def style_for(obj):
    dto = obj.dto
    kind = obj.kind
    d_edge, d_edge_px, d_vert, d_vert_px, d_fill, d_fill_op, d_label = STYLE_DEFAULTS.get(
        kind, ("white", 1.0, "white", 2.0, None, 0.2, "white"))
    edge = _css(dto.edge_color, d_edge)
    vertex = _css(dto.vertex_color, d_vert)
    fill = _css(dto.fill_color, d_fill)
    label = _css(dto.label_color, d_label)
    fill_opacity = dto.fill_transparency if dto.fill_transparency is not None else d_fill_op
    style = {
        "edge": edge,
        "edge_size": dto.edge_size if dto.edge_size is not None else d_edge_px,
        "vertex": vertex,
        "vertex_size": dto.vertex_size if dto.vertex_size is not None else d_vert_px,
        "fill": fill,
        "fill_opacity": fill_opacity,
        "label": label,
    }
    if kind == "marker":
        mtype = dto.marker_type
        style["primary"] = _css(dto.primary_color, MARKER_PRIMARY.get(mtype, "orange"))
        style["secondary"] = _css(dto.secondary_color, MARKER_SECONDARY.get(mtype, "black"))
        style["fill_opacity"] = 1.0 - (dto.fill_transparency if dto.fill_transparency is not None else 0.0)
    if kind == "textbox":
        style["text"] = _css(dto.mcolor, "white")
        style["fsize"] = dto.fsize
    return style


def _ll(geodesy, pts):
    return [list(geodesy.to_latlon(x, y)) for x, y in pts]


def geom_for(obj, geodesy):
    dto = obj.dto
    kind = obj.kind
    if kind in ("point", "marker", "textbox"):
        lat, lon = geodesy.to_latlon(dto.x, dto.y)
        g = {"type": "point", "lat": lat, "lon": lon, "x": dto.x, "y": dto.y}
        if kind == "marker":
            g["width"] = dto.width
            g["marker_type"] = dto.marker_type
        return g
    if kind in ("seglist", "polygon"):
        g = {"type": "path", "pts": _ll(geodesy, dto.vertices()), "closed": kind == "polygon"}
        if any(dto.vprop):
            g["props"] = list(dto.vprop)
        if dto.edge_tags:
            g["tags"] = [list(t) for t in dto.edge_tags]
        if kind == "polygon":
            g["convex"] = dto.is_convex()
        return g
    if kind == "seglr":
        g = {"type": "path", "pts": _ll(geodesy, dto.vertices()), "closed": False}
        end = dto.ray_end()
        if end:
            g["ray_end"] = list(geodesy.to_latlon(*end))
            g["head_size"] = dto.head_size
        return g
    if kind == "circle":
        lat, lon = geodesy.to_latlon(dto.x, dto.y)
        return {"type": "circle", "lat": lat, "lon": lon, "x": dto.x, "y": dto.y, "radius": dto.radius}
    if kind == "range_pulse":
        lat, lon = geodesy.to_latlon(dto.x, dto.y)
        return {"type": "pulse", "lat": lat, "lon": lon, "radius": dto.radius,
                "duration": dto.effective_duration(), "linger": dto.linger,
                "fill": dto.fill, "fill_invariant": dto.fill_invariant}
    if kind == "comms_pulse":
        return {"type": "path", "pts": _ll(geodesy, dto.triangle()), "closed": True,
                "duration": dto.effective_duration(), "fill": dto.fill}
    if kind == "vector":
        lat, lon = geodesy.to_latlon(dto.x, dto.y)
        tip = geodesy.to_latlon(*dto.head(1.0))
        return {"type": "vector", "lat": lat, "lon": lon, "tip": list(tip), "ang": dto.ang,
                "mag": dto.mag, "head_size": dto.head_size if dto.head_size is not None else 4.0}
    if kind == "arrow":
        return {"type": "path", "pts": _ll(geodesy, dto.outline()), "closed": True}
    if kind == "wedge":
        return {"type": "path", "pts": _ll(geodesy, dto.outline()), "closed": True}
    if kind == "oval":
        return {"type": "path", "pts": _ll(geodesy, dto.vertices()), "closed": True}
    if kind == "grid":
        width, height = dto.nx * dto.cell_size, dto.ny * dto.cell_size
        low, high = dto.scale()
        return {"type": "grid", "corner": list(geodesy.to_latlon(dto.x0, dto.y0)),
                "east": list(geodesy.to_latlon(dto.x0 + width, dto.y0)),
                "north": list(geodesy.to_latlon(dto.x0, dto.y0 + height)),
                "nx": dto.nx, "ny": dto.ny, "cols": dto.cols, "rows": dto.rows,
                "vals": [round(v, 4) for v in dto.vals[0]], "min": low, "max": high,
                "var": dto.cell_vars[0]}
    return {"type": "none"}


def geo_to_dict(obj, geodesy):
    dto = obj.dto
    d = {
        "id": obj.id, "kind": obj.kind, "var": obj.var, "community": obj.community,
        "label": obj.label, "rev": obj.rev, "time": dto.time, "duration": dto.duration,
        "recv_time": obj.recv_time, "style": style_for(obj), "geom": geom_for(obj, geodesy),
        "spec": "" if obj.kind == "grid" else obj.spec,
    }
    extra = {}
    if dto.msg:
        extra["msg"] = dto.msg
    if dto.source:
        extra["source"] = dto.source
    if dto.type and obj.kind != "marker":
        extra["type"] = dto.type
    if obj.kind == "textbox":
        extra["messages"] = list(dto.messages)
    if extra:
        d["extra"] = extra
    return d


def op_areas(lines, geodesy):
    """(areas, bad_lines) from op_vertex lines; consecutive vertices of a group form one outline."""
    areas, bad = [], []
    for line in lines:
        kv = {}
        for pair in line.split(","):
            left, _, right = pair.partition("=")
            kv[left.strip().lower()] = right.strip()
        lat, lon = kv.get("lat", ""), kv.get("lon", "")
        x, y = kv.get("xpos", kv.get("x", "")), kv.get("ypos", kv.get("y", ""))
        if is_number(lat) and is_number(lon):
            point = [float(lat), float(lon)]
        elif is_number(x) and is_number(y):
            point = list(geodesy.to_latlon(float(x), float(y)))
        else:
            bad.append(line)
            continue
        group = kv.get("group", "")
        if not areas or areas[-1]["group"] != group:
            width = kv.get("lwidth", "")
            areas.append({"group": group, "pts": [], "labels": [], "looped": kv.get("looped", "").lower() == "true",
                          "lwidth": max(1.0, float(width)) if is_number(width) else 1.0,
                          "lcolor": _css(kv.get("lcolor", ""), "white")})
        areas[-1]["pts"].append(point)
        areas[-1]["labels"].append(kv.get("label", ""))
    return areas, bad


# ---------------------------------------------------------------------------
# Scope
# ---------------------------------------------------------------------------

class ScopeStore:
    def __init__(self):
        self.vars = {}       # var -> dict
        self.changed = set()

    def ensure(self, var):
        if var not in self.vars:
            self.vars[var] = {"var": var, "value": None, "time": None, "source": "", "community": "", "count": 0}
            self.changed.add(var)

    def update(self, msg, start_time):
        entry = self.vars.get(msg.name)
        if entry is None:
            self.ensure(msg.name)
            entry = self.vars[msg.name]
        if msg.is_double():
            value = msg.double()
        elif msg.is_binary():
            value = f"<binary {len(msg.binary_data())} bytes>"
        else:
            value = msg.string()
        entry.update({"value": value, "time": round(msg.time - start_time, 2), "utc": msg.time,
                      "source": msg.src, "community": msg.community})
        entry["count"] += 1
        self.changed.add(msg.name)

    def put(self, name, value, msg, start_time):
        """A derived entry (a tracked field such as NODE_REPORT[abe].SPD) with its resolved value."""
        entry = self.vars.get(name)
        if entry is None:
            self.ensure(name)
            entry = self.vars[name]
        entry.update({"value": value, "time": round(msg.time - start_time, 2), "utc": msg.time,
                      "source": msg.src, "community": msg.community})
        entry["count"] += 1
        self.changed.add(name)

    def remove(self, var):
        if var in self.vars:
            del self.vars[var]
            self.changed.add(var)
            return True
        return False

    def drain(self):
        out = {v: dict(self.vars[v]) if v in self.vars else None for v in sorted(self.changed)}
        self.changed.clear()
        return out

    def all(self):
        return {v: dict(e) for v, e in self.vars.items()}
