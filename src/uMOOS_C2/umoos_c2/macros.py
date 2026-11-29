# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
Macro expansion for operator posts: mouse contexts, buttons and actions.

Both $(KEY) and $[KEY] forms are honored, as in pMarineViewer. Values that
end up numeric are posted as doubles, quoted strings are posted without the
quotes, everything else is posted as a string.

The click macros are the point being handled. $[SEGLIST] and $[POLYGON]
are the drawn vertices in the XYSegList / XYPolygon spec form,
pts={x1,y1:x2,y2:...}; $[RADIUS] is a drawn circle in meters. The stored
cursor and clicks (pointer.py) are $[CURSOR_*], $[LCLICK_*], $[RCLICK_*] in
every operator post.
"""

from pymoos2.core.strutil import (
    double_to_string, double_to_string_x, is_number, macro_expand, strip_quotes,
)
from pymoos2.dtos.geometry.planar import rel_ang

import math

from umoos_c2.pointer import Point


class ClickContext:
    """Everything a mouse-driven post may refer to."""

    def __init__(self, x, y, lat, lon, utc, ix=0, bix=0, vname_closest="", active_vname="",
                 active_x=None, active_y=None, label="", pts_xy=None, radius=None, point=None,
                 pointer=None):
        self.x = x
        self.y = y
        self.lat = lat
        self.lon = lon
        self.utc = utc
        self.ix = ix
        self.bix = bix
        self.vname_closest = vname_closest
        self.active_vname = active_vname
        self.active_x = active_x
        self.active_y = active_y
        self.label = label
        self.pts_xy = pts_xy or []
        self.radius = radius
        self.point = point or Point(lat=lat, lon=lon, local_x=x, local_y=y)
        self.pointer = pointer or {}

    def mapping(self):
        sx = round(self.x, 1)
        sy = round(self.y, 1)
        pts = ":".join(f"{double_to_string_x(px, 1)},{double_to_string_x(py, 1)}" for px, py in self.pts_xy)
        m = dict(self.pointer)
        m.update({k: v for k, v in self.point.macros().items() if k not in ("LAT", "LON", "UTC", "HIT")})
        m.update({
            "XPOS": double_to_string_x(sx, 1),
            "X": double_to_string(sx, 0),
            "YPOS": double_to_string_x(sy, 1),
            "Y": double_to_string(sy, 0),
            "IX": str(self.ix),
            "BIX": str(self.bix),
            "UTC": double_to_string(self.utc, 3),
            "LAT": double_to_string(self.lat, 8),
            "LON": double_to_string(self.lon, 8),
            "LATLON": f"{double_to_string(self.lat, 8)},{double_to_string(self.lon, 8)}",
            "VNAME_CLOSEST": self.vname_closest,
            "UP_VNAME_CLOSEST": self.vname_closest.upper(),
            "VNAME": self.active_vname,
            "UP_VNAME": self.active_vname.upper(),
            "LABEL": self.label,
            "LOCAL_X": double_to_string_x(sx, 1),
            "LOCAL_Y": double_to_string_x(sy, 1),
            "SEGLIST": f"pts={{{pts}}}" if pts else "",
            "POLYGON": f"pts={{{pts}}}" if pts else "",
            "RADIUS": double_to_string_x(self.radius, 1) if self.radius is not None else "",
        })
        if self.active_x is not None and self.active_y is not None:
            m["HDG"] = double_to_string(rel_ang(self.active_x, self.active_y, sx, sy), 2)
            m["BRG"] = m["HDG"]
            m["DIST"] = double_to_string(math.hypot(sx - self.active_x, sy - self.active_y), 1)
        else:
            m["HDG"] = m["BRG"] = "0.00"
            m["DIST"] = "0.0"
        return m


VAR_NAME_MACROS = ("VNAME_CLOSEST", "UP_VNAME_CLOSEST", "VNAME", "UP_VNAME")


def expand_all(text, mapping):
    for key in sorted(mapping, key=len, reverse=True):
        text = macro_expand(text, key, mapping[key])
    return text


def typed_value(raw):
    """Post type for an expanded value: (value, is_double)."""
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return strip_quotes(s), False
    if is_number(s):
        return float(s), True
    return s, False


def expand_click_post(var, value, ctx):
    """
    Expand one context post against a click. Variable names may carry the
    VNAME macros (RETURN_$[UP_VNAME_CLOSEST]); values may carry everything.
    Returns (var, value) with value typed for notify().
    """
    mapping = ctx.mapping()
    var = expand_all(var, {k: mapping[k] for k in VAR_NAME_MACROS})
    if is_number(value.strip()):
        return var, float(value)
    expanded = expand_all(value, mapping)
    val, _ = typed_value(expanded)
    return var, val


def expand_button_post(var, value, active_vname, utc, bix, pointer=None):
    """
    Buttons and actions: a variable ending in _$[VNAME] uses the active
    vehicle; values may use $(UTC) and $(BIX). Mirrors PMV_MOOSApp::handlePendingGUI.
    Values may also use the stored cursor and clicks ($[LCLICK_LOCAL_X], ...).
    """
    var = macro_expand(var, "VNAME", active_vname.upper())
    var = macro_expand(var, "UP_VNAME", active_vname.upper())
    s = value.strip()
    if pointer and ("CLICK_" in s or "CURSOR_" in s):
        s = expand_all(s, pointer)
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return var, strip_quotes(s)
    if is_number(s):
        return var, float(s)
    if s in ("$[UTC]", "$(UTC)"):
        return var, float(utc)
    if s in ("$[BIX]", "$(BIX)"):
        return var, float(bix)
    s = macro_expand(s, "UTC", double_to_string(utc, 3))
    s = macro_expand(s, "BIX", str(bix))
    return var, s


def dash_number(v):
    """Compact text for a widget number: 2 -> '2', 2.50 -> '2.5', 0.1 -> '0.1'."""
    s = f"{float(v):.4f}".rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def expand_dash_post(widget, value, active_vname, utc, pointer=None):
    """
    Turn a dash widget event into posts: a list of (var, typed value).
    Controls fill $[VAL] in the widget's value template; toggles map a bool
    to the on/off strings; buttons post their configured list. Variable
    names may carry $[UP_VNAME] / $[VNAME] for the active vehicle, and
    var=A:B:C sends the same value to every name (one speed to every
    behavior that has one). Merging into a previous value is the app's job.
    """
    if widget.type == "button":
        sval = ""                      # a button's val= is the value itself
    elif widget.type == "toggle":
        on = value is True or str(value).lower() in ("true", "1", "on", str(widget.on).lower())
        sval = widget.on if on else widget.off
    elif widget.type in ("slider", "dial", "number"):
        if not is_number(str(value)):
            return []
        sval = dash_number(value)
    else:
        sval = str(value)
    template = widget.val or "$[VAL]"
    text = macro_expand(template, "VAL", sval)
    text = macro_expand(text, "UTC", double_to_string(utc, 3))
    if pointer:
        text = expand_all(text, pointer)
    val, _ = typed_value(text)
    out = []
    for var in (widget.vars or [widget.var]):
        var = macro_expand(var, "VNAME", active_vname.upper())
        var = macro_expand(var, "UP_VNAME", active_vname.upper())
        out.append((var, val))
    return out


def expand_cmd_value(sval, target, pointer=None):
    """cmd items: $[targ] in a string value becomes the target vehicle name; the stored clicks expand too."""
    text = macro_expand(sval, "targ", target)
    return expand_all(text, pointer) if pointer else text
