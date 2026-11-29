# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Gander Robotics, Inc. Part of uMOOS_C2, owned by Gander Robotics, Inc.
# Plugin interface and example: MIT-licensed so plugins can use any license; see LICENSE.
# <<< SPDX-LICENSE <<<
"""
Lawnmower survey: a uDashFast plugin for uMOOS_C2. The operator sets up a
whole BHV_Waypoint lawnmower (center, size, rows, lane spacing, rotation,
speed), sees the area the lanes will cover on the map, and sends it as one
update.

    dash = type=plugin, name=lawnmower_survey, label=Survey, var=SURVEY_UPDATE,
           init={points=format=lawnmower,label=A,x=20,y=-120,width=205,height=200,lane_width=30,rows=east-west,degs=0},
           start={AUTONOMY_MODE=SURVEY # RETURN=false # STATION_KEEP=false}

Settings: var (the behavior's updates variable, SURVEY_UPDATE), init (the
lawnmower the form starts from), speed (1.5 m/s), start (posts made with
the survey while "Start surveying" is on, # separated, as on a button
line), outline_color (yellow), helm_var (IVPHELM_STATE; empty to not
watch the helm). The form follows the last lawnmower posted to var until a
field is edited, so a click context or button that moves the survey shows
up here. "<label>: set center" in the map's right-click menu puts the
clicked local x, y in the center fields.

pHelmIvP discards behavior updates while it does not have control
(IVPHELM_STATE=PARK, e.g. before DEPLOY): Iterate() clears the info
buffer's deltas and returns. The preview and status say so; deploy first,
then send.
"""

import math

from umoos_c2.dash_plugin import DashPlugin, Label, Text, Select, Number, Slider, Dial, Toggle, Button, Preview, Status

ROWS = ["east-west", "north-south"]
OUTLINE = "survey_outline"


def fields(spec):
    out = {}
    for part in str(spec).split(","):
        k, _, v = part.partition("=")
        if v:
            out[k.strip().lower()] = v.strip()
    return out


def number(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def typed(text):
    try:
        return float(text)
    except ValueError:
        return text


def pattern(v):
    """
    The block as BHV_Waypoint builds it (XYPatternBlock): lanes along compass
    degs (north-south rows) or degs+90 (east-west), the first lane on one edge
    and lane_width steps across until the block is covered, so the last lane
    can run past the far edge. A pattern angle below 1 is ignored there
    (setParam takes angle >= 1), so degs goes out in [0, 360). Returns (corners of the covered area, lanes,
    lane length, overrun past the block edge).
    """
    ns = v["rows"] == "north-south"
    along, across = (v["height"], v["width"]) if ns else (v["width"], v["height"])
    lanes = math.floor(across / v["lane_width"] + 1 + 0.99999)
    span = (lanes - 1) * v["lane_width"]
    a = math.radians(v["degs"] % 360 + (0 if ns else 90))
    d = (math.sin(a), math.cos(a))
    p = (math.cos(a), -math.sin(a))
    corners = [(v["x"] + p[0] * u + d[0] * w, v["y"] + p[1] * u + d[1] * w)
               for u, w in ((-across / 2, -along / 2), (-across / 2 + span, -along / 2),
                            (-across / 2 + span, along / 2), (-across / 2, along / 2))]
    return corners, lanes, along, span - across


class LawnmowerSurvey(DashPlugin):
    title = "Lawnmower survey"
    grid = (10, 4)
    captures = {"center": {"x": "local_x", "y": "local_y"}}

    def __init__(self, settings, ctx):
        super().__init__(settings, ctx)
        s = self.settings
        self.var = s.get("var", "SURVEY_UPDATE")
        self.init = fields(s.get("init", "points=format=lawnmower,label=A,x=0,y=0,width=200,height=100,"
                                         "lane_width=20,rows=east-west,degs=0").replace("points=", "", 1))
        self.speed = number(s.get("speed"), 1.5)
        self.start = [tuple(p.strip() for p in post.split("=", 1)) for post in s.get("start", "").split("#") if "=" in post]
        self.color = s.get("outline_color", "yellow")
        self.helm_var = s.get("helm_var", "IVPHELM_STATE")
        self.subscribe = (self.helm_var,) if self.helm_var else ()
        self.helm = ""
        self.shown = False

    def layout(self, settings):
        i, v = self.init, self.var
        rows = i.get("rows", "east-west").lower()
        items = {
            "1x1": Label("Label"),
            "1x2": Text("label", init=i.get("label", "A"), max_len=16, track=f"{v}:label"),
            "1x3": Label("Rows"),
            "1x4": Select("rows", ROWS, init=rows if rows in ROWS else ROWS[0], track=f"{v}:rows"),
            "2x1": Label("Center x"),
            "2x2": Number("x", step=1, units="m", init=number(i.get("x"), 0), track=f"{v}:x"),
            "2x3": Label("Center y"),
            "2x4": Number("y", step=1, units="m", init=number(i.get("y"), 0), track=f"{v}:y"),
            "3x1": Label("Width (E-W)"),
            "3x2": Number("width", 10, 5000, step=5, units="m", init=number(i.get("width"), 200), track=f"{v}:width"),
            "3x3": Label("Height (N-S)"),
            "3x4": Number("height", 10, 5000, step=5, units="m", init=number(i.get("height"), 100), track=f"{v}:height"),
            "4x1": Label("Lane spacing"),
            "4x2": Slider("lane_width", 2, 100, step=1, units="m", init=number(i.get("lane_width"), 20),
                          track=f"{v}:lane_width", span="1x3"),
            "5x1": Label("Speed"),
            "5x2": Slider("speed", 0.2, 3.0, step=0.1, units="m/s", init=self.speed, track=f"{v}:speed", span="1x3"),
            "6x1": Label("Rotation"),
            "6x2": Dial("degs", 0, 360, step=1, wrap=True, units="deg", init=number(i.get("degs"), 0),
                        track=f"{v}:degs", span="3x2"),
            "7x4": Button("show", "Show outline"),
            "8x4": Button("send", "Send survey", confirm=True, color="light_green"),
            "9x1": Preview(span="1x4"),
            "10x1": Status(span="1x4"),
        }
        if self.start:
            items["6x4"] = Toggle("start", "Start surveying", init=True)
        return items

    def spec(self, v):
        return (f"points=format=lawnmower,label={v['label'] or 'survey'},x={v['x']:g},y={v['y']:g},"
                f"width={v['width']:g},height={v['height']:g},lane_width={v['lane_width']:g},"
                f"rows={v['rows']},degs={v['degs'] % 360:g}")

    def posts(self, v):
        out = [(self.var, self.spec(v)), (self.var, f"speed={v['speed']:g}")]
        if v.get("start"):
            out += [(var, typed(val)) for var, val in self.start]
        return out

    def summary(self, v):
        _, lanes, along, overrun = pattern(v)
        length = lanes * along + (lanes - 1) * v["lane_width"]
        text = f"{lanes} lanes, {length / 1000:.2f} km, about {length / v['speed'] / 60:.0f} min at {v['speed']:g} m/s"
        return text + (f"; the last lane runs {overrun:.0f} m past the block" if overrun > 0.05 else "")

    def preview(self, values):
        lines = [f"{var} = {val:g}" if isinstance(val, float) else f"{var} = {val}" for var, val in self.posts(values)]
        lines.append(self.summary(values))
        if self.helm == "PARK":
            lines.append("helm is PARK: pHelmIvP drops behavior updates until it has control; DEPLOY first")
        return "\n".join(lines)

    def outline_post(self, v, active=True):
        pts = ":".join(f"{x:.1f},{y:.1f}" for x, y in pattern(v)[0])
        return ("VIEW_POLYGON", f"pts={{{pts}}},label={OUTLINE},edge_color={self.color},edge_size=2,"
                                f"vertex_size=0,active={'true' if active else 'false'}")

    def on_button(self, name, values):
        if name == "show":
            self.shown = True
            self.status = f"outline of {values['label'] or 'survey'} on the map (not sent)"
            return [self.outline_post(values)]
        if name == "send":
            out = self.posts(values)
            if self.shown:
                out.append(self.outline_post(values, active=False))
                self.shown = False
            self.status = f"sent {values['label'] or 'survey'}: {self.summary(values)}"
            if self.helm == "PARK":
                self.status = f"sent {values['label'] or 'survey'} while the helm is PARK: it was dropped; DEPLOY, then Send again"
            return out
        return None

    def on_mail(self, var, value):
        if var == self.helm_var:
            self.helm = str(value)
