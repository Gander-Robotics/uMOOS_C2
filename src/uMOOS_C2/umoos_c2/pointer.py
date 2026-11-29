# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
The operator's mouse: the cursor, the last left click and the last right
click (a long press on touch). Kept in uMOOS_C2 only, never posted.

Every record has the same fields. local_x/local_y are meters on the MOOS
local grid (computed here from lat/lon, the same geodesy as every post).
canvas_* is the map element, measured from its top left as CSS left/top;
window_* is the browser window (clientX/clientY).

Macros: the field name upper-cased behind CURSOR_, LCLICK_ or RCLICK_,
e.g. $[LCLICK_LOCAL_X], $[RCLICK_CANVAS_TOP_PCT], $[CURSOR_LAT], plus
_HIT (the label of the object under the click) and _UTC.
"""

import math
import re
from dataclasses import dataclass, asdict

from pymoos2.core.strutil import double_to_string, double_to_string_x

FIELDS = (
    ("lat", 8), ("lon", 8),
    ("local_x", 1), ("local_y", 1),
    ("canvas_left_px", 0), ("canvas_top_px", 0),
    ("canvas_left_pct", 2), ("canvas_top_pct", 2),
    ("window_left_px", 0), ("window_top_px", 0),
    ("canvas_width_px", 0), ("canvas_height_px", 0),
    ("zoom", 2), ("m_per_px", 4),
)
FIELD_NAMES = tuple(n for n, _ in FIELDS)
PREFIXES = {"cursor": "CURSOR_", "left": "LCLICK_", "right": "RCLICK_"}
UNRESOLVED = re.compile(r"\$[\(\[]((?:CURSOR|LCLICK|RCLICK)_[A-Z_]+)[\)\]]")


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if math.isfinite(f) else 0.0


@dataclass
class Point:
    lat: float = 0.0
    lon: float = 0.0
    local_x: float = 0.0
    local_y: float = 0.0
    canvas_left_px: float = 0.0
    canvas_top_px: float = 0.0
    canvas_left_pct: float = 0.0
    canvas_top_pct: float = 0.0
    window_left_px: float = 0.0
    window_top_px: float = 0.0
    canvas_width_px: float = 0.0
    canvas_height_px: float = 0.0
    zoom: float = 0.0
    m_per_px: float = 0.0
    button: str = ""
    hit: str = ""
    time: float = 0.0
    client: str = ""

    @classmethod
    def from_msg(cls, d, to_xy, time=0.0, client=""):
        """A browser record; local_x/local_y come from lat/lon through to_xy, not from the browser."""
        d = d if isinstance(d, dict) else {}
        p = cls(**{n: _num(d.get(n)) for n in FIELD_NAMES},
                button=str(d.get("button") or ""), hit=str(d.get("hit") or ""), time=time, client=client)
        p.local_x, p.local_y = to_xy(p.lat, p.lon)
        return p

    def macros(self, prefix=""):
        m = {}
        for name, digits in FIELDS:
            v = getattr(self, name)
            if name in ("lat", "lon"):
                m[prefix + name.upper()] = double_to_string(v, digits)
            elif digits == 0:
                m[prefix + name.upper()] = str(int(round(v)))
            else:
                m[prefix + name.upper()] = double_to_string_x(round(v, digits), digits)
        m[prefix + "HIT"] = self.hit
        m[prefix + "UTC"] = double_to_string(self.time, 3)
        return m

    def to_dict(self):
        return asdict(self)


class Pointer:
    """cursor, left and right: the latest Point of each, or None."""

    def __init__(self):
        self.cursor = None
        self.left = None
        self.right = None

    def update(self, kind, point):
        if kind in PREFIXES:
            setattr(self, kind, point)

    def macros(self):
        m = {}
        for kind, prefix in PREFIXES.items():
            p = getattr(self, kind)
            if p is not None:
                m.update(p.macros(prefix))
        return m


def unresolved(text):
    """Pointer macros left in text: the click or cursor they need has not happened yet."""
    return UNRESOLVED.findall(text) if isinstance(text, str) else []
