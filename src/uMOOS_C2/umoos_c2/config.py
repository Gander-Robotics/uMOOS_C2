# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: AGPL-3.0-or-later WITH AdditionRef-uMOOS-C2-plugin-exception
# Copyright (c) 2026 Gander Robotics, Inc. uMOOS_C2 is owned by Gander Robotics, Inc.
# Licensed under the GNU AGPL v3 or later with the uMOOS_C2 plugin exception; see LICENSE.
# Plugins that uMOOS_C2 loads may be licensed under any terms (see LICENSE).
# <<< SPDX-LICENSE <<<
"""
uMOOS_C2 configuration.

Accepts the complete pMarineViewer ProcessConfig vocabulary so an existing
block parses unchanged, plus the uMOOS_C2 keys (web server, roles, start
view, basemaps, drawn contexts). Keys that only made sense for the FLTK
window (pan in image pixels, zoom multipliers, fonts, color schemes) are
accepted and reported as superseded so a mission author knows what to
remove. Scalars are last-in-file wins; repeated keys accumulate in order.
"""

import json
import os
import re
from dataclasses import dataclass, field

from pymoos2.core.strutil import (
    parse_string_q, parse_kv, strip_quotes, strip_braces, is_number, to_bool,
)
from pymoos2.dtos.geometry.colors import is_color, to_css


def _css(color):
    """MOOS color string to CSS, or the original text when it is not a color."""
    if not color:
        return ""
    out = to_css(color)
    return out if out else color

WORD_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20,
}

# pMarineViewer keys that shape the FLTK window and have no meaning here.
SUPERSEDED_KEYS = {
    "set_pan_x": "start_view", "set_pan_y": "start_view", "pan_x": "start_view", "pan_y": "start_view",
    "zoom": "start_view", "set_zoom": "start_view",
    "appcast_font_size": "browser zoom", "procs_font_size": "browser zoom", "nodes_font_size": "browser zoom",
    "appcast_color_scheme": "browser theme", "realmcast_color_scheme": "browser theme",
    "appcast_width": "panel layout", "appcast_height": "panel layout", "infocast_width": "panel layout",
    "infocast_height": "panel layout", "infocast_nodes_width": "panel layout",
    "full_screen": "browser", "gui_size": "browser", "layout": "panel layout",
    "hash_delta": "grid overlay", "hash_viewable": "grid overlay", "hash_shade": "grid overlay",
    "back_shade": "basemap", "tiff_viewable": "layer control", "tiff_type": "layer control",
    "null_tiff": "basemap",
    "vector_length_zoom": "layer control",
    "drop_point_coords": "layer control",
    "drop_point_vertex_size": "layer control", "op_area_line_shade": "layer control",
    "bearing_lines_viewable": "nothing (never drawn by pMarineViewer)",
    "refresh_mode": "per-client selection", "content_mode": "per-client selection",
    "center_view": "per-client view", "extrap_policy": "nothing (position source is the report)",
}

# Toggles that map to initial layer visibility in the browser.
VIEWABLE_KEYS = {
    "polygon_viewable_all": "polygon", "polygon_viewable_labels": "polygon_labels",
    "seglist_viewable_all": "seglist", "seglist_viewable_labels": "seglist_labels",
    "seglr_viewable_all": "seglr", "seglr_viewable_labels": "seglr_labels",
    "point_viewable_all": "point", "point_viewable_labels": "point_labels",
    "vector_viewable_all": "vector", "vector_viewable_labels": "vector_labels",
    "circle_viewable_all": "circle", "circle_viewable_labels": "circle_labels",
    "grid_viewable_all": "grid", "grid_viewable_labels": "grid_labels",
    "marker_viewable_all": "marker", "marker_viewable_labels": "marker_labels",
    "range_pulse_viewable_all": "range_pulse", "pulses_viewable_all": "range_pulse",
    "comms_pulse_viewable_all": "comms_pulse", "node_pulse_viewable_all": "comms_pulse",
    "wedge_viewable_all": "wedge", "oval_viewable_all": "oval", "arrow_viewable_all": "arrow",
    "textbox_viewable_all": "textbox",
    "oparea_viewable_all": "oparea", "oparea_viewable_labels": "oparea_labels",
    "op_area_viewable_all": "oparea", "op_area_viewable_labels": "oparea_labels",
    "datum_viewable": "datum", "drop_point_viewable_all": "drop",
    "trails_viewable": "trails", "trails_connect_viewable": "trails_connect",
    "vehicles_viewable": "vehicles",
}


@dataclass
class Button:
    row: int
    col: int
    label: str = ""
    color: str = ""
    posts: list = field(default_factory=list)      # [(var, raw_value)]

    @property
    def id(self):
        return f"{self.row}x{self.col}"

    def to_dict(self):
        return {"id": self.id, "row": self.row, "col": self.col, "label": self.label or f"button_{self.id}",
                "color": _css(self.color), "posts": [{"var": v, "value": val} for v, val in self.posts]}


def button_cell(suffix):
    """(row, col) for a button_ key suffix: RxC, or a pMarineViewer index N (number or word),
    which fills two rows column by column (1 over 2, 3 over 4, ...)."""
    s = suffix.strip().lower()
    m = re.fullmatch(r"(\d+)x(\d+)", s)
    if m:
        r, c = int(m.group(1)), int(m.group(2))
        return (r, c) if r >= 1 and c >= 1 else None
    n = int(s) if s.isdigit() else WORD_NUMBERS.get(s)
    if not n or n < 1:
        return None
    return ((n - 1) % 2 + 1, (n - 1) // 2 + 1)


@dataclass
class Action:
    var: str
    value: str
    menu_key: str = ""
    divider: bool = False

    def to_dict(self):
        return {"var": self.var, "value": self.value, "menu_key": self.menu_key, "divider": self.divider}


INPUT_MACROS = {"SEGLIST": "seglist", "POLYGON": "polygon", "RADIUS": "circle"}
INPUT_MACRO_RE = re.compile(r"\$[\(\[](SEGLIST|POLYGON|RADIUS)[\)\]]")


def input_kinds(posts):
    """The drawn inputs a context's posts ask for: a subset of seglist, polygon, circle."""
    return {INPUT_MACROS[m] for var, val in posts for m in INPUT_MACRO_RE.findall(f"{var}={val}")}


@dataclass
class Context:
    """
    One mouse context. What the operator does before it posts follows from
    its macros: $[SEGLIST] draws a line, $[POLYGON] a polygon, $[RADIUS] a
    circle; anything else posts on the click.
    """
    name: str
    side: str = "any"              # left, right, any (a hint only in uMOOS_C2)
    confirm: bool = False
    merge: bool = False            # repost the last full value of each var with the posted fields replaced
    base: str = ""                 # merge fallback before any value of the var has been seen
    posts: list = field(default_factory=list)      # [(var, raw_value)]
    source: str = "config"
    error: str = ""

    @property
    def input(self):
        kinds = input_kinds(self.posts)
        return kinds.pop() if len(kinds) == 1 else "point"

    def add_posts(self, posts):
        """Append posts unless that would ask for two kinds of drawing; error says why."""
        kinds = input_kinds(self.posts + list(posts))
        if len(kinds) > 1:
            self.error = (f"context '{self.name}' mixes {' and '.join(sorted(kinds))}: one of $[SEGLIST], "
                          f"$[POLYGON] or $[RADIUS] per context")
            return False
        self.posts.extend(posts)
        return True

    def to_dict(self):
        return {"name": self.name, "side": self.side, "input": self.input, "confirm": self.confirm,
                "merge": self.merge, "posts": [{"var": v, "value": val} for v, val in self.posts]}


@dataclass
class CmdItem:
    label: str
    var: str
    sval: str = None
    dval: float = None
    receivers: list = field(default_factory=list)
    color: str = ""

    def to_dict(self):
        return {"label": self.label, "var": self.var, "sval": self.sval, "dval": self.dval,
                "receivers": list(self.receivers), "color": _css(self.color)}


def split_fields(text, sep=","):
    """Split 'k=v, k=v' on commas that sit outside double quotes, braces and
    parentheses, so `title=Track (x,y)` and `post={A=1,B=2}` survive."""
    out, buf, depth, quoted = [], [], 0, False
    for ch in text:
        if ch == '"':
            quoted = not quoted
        elif not quoted and ch in "{(":
            depth += 1
        elif not quoted and ch in "})":
            depth = max(0, depth - 1)
        if ch == sep and not quoted and depth == 0:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return [t.strip() for t in out if t.strip()]


def kv_fields(text):
    """(key, value) pairs from split_fields; keys lower-cased, value None when there is no '='."""
    pairs = []
    for tok in split_fields(text):
        if "=" in tok:
            k, v = tok.split("=", 1)
            pairs.append((k.strip().lower(), v.strip()))
        else:
            pairs.append((tok.lower(), None))
    return pairs


THEMES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "themes.json")
_THEMES = None


def theme_catalog():
    """name -> mode ('dark' | 'light') from static/themes.json, the curated palettes."""
    global _THEMES
    if _THEMES is None:
        try:
            with open(THEMES_FILE) as f:
                _THEMES = {k: v.get("mode", "dark") for k, v in json.load(f).items()}
        except (OSError, ValueError):
            _THEMES = {"graphite": "dark", "solarized-light": "light"}
    return _THEMES


DASH_TYPES = ("slider", "dial", "number", "text", "toggle", "select", "button", "plugin")
DASH_NUMERIC = ("slider", "dial", "number")


@dataclass
class DashWidget:
    """
    One `dash = ...` line: one real-time control, one row, file order. Every
    control is the same three things: a type, the variable(s) it publishes
    to, and the variable it tracks. The tracked value is shown under the
    control and can be captured into it; nothing else is special-cased.
    """
    id: str
    type: str                      # slider dial number text toggle select button
    label: str = ""
    var: str = ""                  # publish to: colon-separated names, $[UP_VNAME] = active vehicle
    vars: list = field(default_factory=list)
    val: str = "$[VAL]"            # value template; $[VAL] is the control's value
    merge: bool = False            # repost the last full value of var with the val fields replaced
    base: str = ""                 # merge fallback before any value of var has been seen
    source: str = ""               # track: a variable, or special@KIND (see tracked.py)
    sub_var: str = ""              # one k=v field of it
    name: str = ""                 # the instance of a special: a vehicle name, or active
    tracked: object = None         # the parsed Tracked descriptor, or None
    min: float = None
    max: float = None
    step: float = None
    init: object = None
    wrap: bool = False             # dial: circular range (headings)
    units: str = ""
    on: str = "true"               # toggle values
    off: str = "false"
    options: list = field(default_factory=list)  # select
    send: str = "release"          # slider/dial: release | live
    confirm: bool = False
    plugin: str = ""               # type=plugin: the plugin's name (plugins.py finds the file)
    settings: dict = field(default_factory=dict)  # type=plugin: every other key, passed to the plugin

    def to_dict(self):
        if self.type == "plugin":
            return {"id": self.id, "type": self.type, "label": self.label, "plugin": self.plugin}
        return {"id": self.id, "type": self.type, "label": self.label, "var": self.var, "vars": list(self.vars),
                "val": self.val, "merge": self.merge, "source": self.tracked.key() if self.tracked else "",
                "min": self.min, "max": self.max, "step": self.step, "init": self.init, "wrap": self.wrap,
                "units": self.units, "on": self.on, "off": self.off, "options": list(self.options),
                "send": self.send, "confirm": self.confirm}


GRAPH_TYPES = ("time", "ss")


@dataclass
class GraphSpec:
    """One `graph = ...` line for uGraphViz: variables against time, or
    one variable against another (type=ss, state space)."""
    id: str
    type: str = "time"
    title: str = ""
    series: list = field(default_factory=list)   # Tracked descriptors (tracked.py)
    labels: list = field(default_factory=list)
    colors: list = field(default_factory=list)
    x: object = None                             # ss: Tracked on the x axis
    y: object = None                             # ss: Tracked on the y axis
    ylim: tuple = None                           # (lo, hi) or None for auto
    xlim: tuple = None                           # ss only
    window: float = 120.0                        # seconds of history shown while live; 0 = all
    units: str = ""
    invert: bool = False                         # depth-style axis, positive down
    equal: bool = False                          # ss: equal scale on both axes
    page: str = "Graphs"

    def to_dict(self):
        return {"id": self.id, "type": self.type, "title": self.title, "series": [t.key() for t in self.series],
                "labels": list(self.labels), "colors": [_css(c) for c in self.colors],
                "x": self.x.key() if self.x else "", "y": self.y.key() if self.y else "",
                "ylim": list(self.ylim) if self.ylim else None, "xlim": list(self.xlim) if self.xlim else None,
                "window": self.window, "units": self.units, "invert": self.invert, "equal": self.equal,
                "page": self.page}


@dataclass
class WatchClusterSpec:
    key: str
    variables: list = field(default_factory=list)


class ViewerConfig:
    """Parsed uMOOS_C2 / pMarineViewer configuration."""

    def __init__(self):
        # web
        self.web_bind = "0.0.0.0"
        self.web_port = 8800
        self.operator_token = ""
        self.allow_remote_operators = True
        self.frame_rate = 10.0
        self.open_browser = True           # open the default browser on this machine once the server is up
        self.show_images = False           # tiff_file / image lines are kept for compatibility; the map is a web basemap
        self.local_operator = "host"       # host: browsers on this machine are operators via any of its
                                           # addresses; loopback: only 127.0.0.1; none: everyone needs the password
        self.theme = "dark"                # dark | light | auto: startup mode on a device with no choice saved
        self.font_sans = ""                # CSS font stack for general text (default: the system UI font, as VS Code)
        self.font_mono = ""                # CSS font stack for casts, scope, readouts (default: Courier)
        self.theme_dark = "graphite"       # palette names from static/themes.json
        self.theme_light = "solarized-light"
        self.fit_buffer = 0.3              # fraction of the fleet extent added around it on a fit
        self.fit_min_span = 100.0          # meters; a fit never zooms tighter than this
        self.device_position_var = ""      # MOOS variable carrying lat=,lon= for the operator's device
        # view
        self.start_view = None             # (lat, lon, zoom) or None -> origin
        self.start_zoom = 16.0
        self.basemaps = []                 # catalog names, first is default
        self.overlays = []
        self.images = []                   # image refs (tiff_file, image)
        self.scene3d = ""                  # 3D scene bundle directory (world-box site), mission-relative or absolute
        self.vehicle_models = []           # [{"name"|"type": key, "file": path, "scale", "yaw", "z"}]
        self.modifier_key = "alt"
        self.position_source = "latlon"
        self.layers = {}                   # layer -> bool initial visibility
        # vehicles
        self.node_report_vars = []
        self.node_report_unc = False
        self.stale_report_thresh = 60.0
        self.stale_remove_thresh = 180.0
        self.vehicles_shape_scale = 1.0
        self.vehicles_name_mode = "names+shortmode"
        self.vehicles_active_color = "red"
        self.vehicles_inactive_color = "yellow"
        self.vehicles_name_color = "white"
        self.vcolors = {}
        self.trails_length = 100
        self.trails_seconds = 0.0
        self.trails_point_size = 1.0
        self.trails_color = "white"
        self.history_size = 500
        self.ignore_names = []
        self.match_names = []
        # infocast
        self.appcast_viewable = True
        self.content_mode = "appcast"
        self.realmcast_channel = ""
        self.realm_flags = {"show_source": True, "show_community": True, "show_subscriptions": True,
                            "wrap": False, "show_masked": True, "trunc": False, "utc": False}
        self.watch_clusters = []
        # operator items
        self.scopes = []
        self.buttons = {}                  # (row, col) -> Button
        self.actions = []
        self.contexts = {}                 # name -> Context
        self.cmd_items = []
        self.dash = []                     # DashWidget, in config order
        self.graphs = []                   # GraphSpec, in config order
        self.history_seconds = 1800.0      # retention of per-variable history
        self.history_points = 5000         # per series before the oldest half is bucketed
        self.history_file = "default"      # default: /tmp/umoos_c2/history_<community>_<port>.json; off: none
        self.lclick_ix_start = 0
        self.rclick_ix_start = 0
        # posts
        self.mission_hash_var = "MISSION_HASH"
        self.mhash_short_var = "MHASH"
        self.beat_flags = []               # [(var, raw_value)]
        self.connection_postings = []      # [(var, raw_value)]
        self.markers = []                  # VIEW_MARKER specs from config
        self.op_vertices = []
        self.log_the_image = False
        self.grid_opaqueness = 0.3
        self.marker_scale = 1.0
        self.datum_size = 2.0
        self.datum_color = "red"
        # bookkeeping
        self.warnings = []
        self.superseded = {}

    # --- parsing entry point ---

    @classmethod
    def from_lines(cls, lines):
        cfg = cls()
        for key, value in lines:
            cfg.handle(key, value)
        cfg.finalize()
        return cfg

    def finalize(self):
        if not self.node_report_vars:
            self.node_report_vars = ["NODE_REPORT_LOCAL", "NODE_REPORT"]
        if self.node_report_unc and "NODE_REPORT_UNC" not in self.node_report_vars:
            self.node_report_vars.append("NODE_REPORT_UNC")
        self.stale_report_thresh = max(2.0, self.stale_report_thresh)
        if not self.basemaps:
            self.basemaps = ["osm"]
        for ref, name in self.superseded.items():
            self.warnings.append(f"'{ref}' is superseded by {name} in uMOOS_C2 and was ignored")

    def warn(self, text):
        if text not in self.warnings:
            self.warnings.append(text)

    # --- dispatch ---

    def handle(self, key, value):
        k = key.strip()
        lk = k.lower()
        v = value.strip()

        if lk in ("apptick", "commstick", "app_logging", "debug", "term_report_interval",
                  "moos_suicide_phrase"):
            return True
        if lk in SUPERSEDED_KEYS:
            self.superseded[lk] = SUPERSEDED_KEYS[lk]
            return True

        if lk.startswith("button_"):
            return self._handle_button(lk[7:], v)
        if lk.startswith("left_context") or lk.startswith("right_context"):
            return self._handle_legacy_context(lk, v)

        handler = self._HANDLERS.get(lk)
        if handler is not None:
            ok = handler(self, v)
            if not ok:
                self.warn(f"Bad value for '{k}': {v}")
            return ok
        if lk in VIEWABLE_KEYS:
            self.layers[VIEWABLE_KEYS[lk]] = to_bool(v, True)
            return True
        self.warn(f"Unhandled config line: {k} = {v}")
        return False

    # --- web and view ---

    def _h_web_bind(self, v):
        self.web_bind = v or "0.0.0.0"
        return True

    def _h_web_port(self, v):
        if not is_number(v):
            return False
        self.web_port = int(float(v))
        return True

    def _h_operator_token(self, v):
        self.operator_token = strip_quotes(v)
        return True

    def _h_operator_password(self, v):
        return self._h_operator_token(v)

    def _h_local_operator(self, v):
        m = v.strip().lower()
        if m in ("true", "yes"):
            m = "host"
        elif m in ("false", "no"):
            m = "none"
        if m not in ("host", "loopback", "none"):
            return False
        self.local_operator = m
        return True

    def _h_show_images(self, v):
        self.show_images = to_bool(v, False)
        return True

    def _h_open_browser(self, v):
        self.open_browser = to_bool(v, True)
        return True

    def _h_font_sans(self, v):
        self.font_sans = strip_quotes(v).strip()
        return True

    def _h_font_mono(self, v):
        self.font_mono = strip_quotes(v).strip()
        return True

    def _h_theme(self, v):
        m = v.strip().lower()
        if m not in ("dark", "light", "auto"):
            return False
        self.theme = m
        return True

    def _h_theme_named(self, mode, v):
        name = strip_quotes(v).strip().lower()
        cat = theme_catalog()
        if name not in cat:
            self.warn(f"theme_{mode} = {name}: unknown palette; known: {', '.join(sorted(cat))}")
            return True
        if cat[name] != mode:
            self.warn(f"theme_{mode} = {name} is a {cat[name]} palette; using it anyway")
        setattr(self, "theme_" + mode, name)
        return True

    def _h_theme_dark(self, v):
        return self._h_theme_named("dark", v)

    def _h_theme_light(self, v):
        return self._h_theme_named("light", v)

    def _h_fit_buffer(self, v):
        self.fit_buffer = max(0.0, float(v))
        return True

    def _h_fit_min_span(self, v):
        self.fit_min_span = max(1.0, float(v))
        return True

    def _h_device_position_var(self, v):
        self.device_position_var = v.strip().upper()
        return True

    def _h_allow_remote_operators(self, v):
        self.allow_remote_operators = to_bool(v, True)
        return True

    def _h_frame_rate(self, v):
        if not is_number(v) or float(v) <= 0:
            return False
        self.frame_rate = min(30.0, float(v))
        return True

    def _h_start_view(self, v):
        kv = dict(parse_kv(v))
        try:
            lat, lon = float(kv["lat"]), float(kv["lon"])
        except (KeyError, ValueError, TypeError):
            return False
        zoom = float(kv["zoom"]) if is_number(kv.get("zoom") or "") else self.start_zoom
        self.start_view = (lat, lon, zoom)
        return True

    def _h_start_zoom(self, v):
        if not is_number(v):
            return False
        self.start_zoom = float(v)
        if self.start_view:
            self.start_view = (self.start_view[0], self.start_view[1], self.start_zoom)
        return True

    def _h_basemap(self, v):
        for name in (n.strip() for n in v.split(",")):
            if name and name not in self.basemaps:
                self.basemaps.append(name)
        return True

    def _h_overlay(self, v):
        for name in (n.strip() for n in v.split(",")):
            if name and name not in self.overlays:
                self.overlays.append(name)
        return True

    def _h_image(self, v):
        v = strip_quotes(v)
        if v and v not in self.images:
            self.images.append(v)
        return True

    def _h_scene3d(self, v):
        self.scene3d = strip_quotes(v)
        return bool(self.scene3d)

    def _h_vehicle_model(self, v):
        kv = dict(parse_kv(v))
        match = [k for k in ("name", "type") if kv.get(k)]
        if len(match) != 1 or not kv.get("file"):
            return False
        try:
            m = {match[0]: kv[match[0]] if match[0] == "name" else kv[match[0]].lower(),
                 "file": strip_quotes(kv["file"]), "scale": float(kv.get("scale", 1.0)),
                 "yaw": float(kv.get("yaw", 0.0)), "z": float(kv.get("z", 0.0))}
        except ValueError:
            return False
        self.vehicle_models.append(m)
        return True

    def _h_modifier_key(self, v):
        if v.lower() not in ("alt", "ctrl", "shift", "meta"):
            return False
        self.modifier_key = v.lower()
        return True

    def _h_position_source(self, v):
        if v.lower() not in ("latlon", "xy"):
            return False
        self.position_source = v.lower()
        return True

    # --- vehicles ---

    def _h_node_report_variable(self, v):
        for name in (n.strip() for n in v.split(",")):
            if name and name not in self.node_report_vars:
                self.node_report_vars.append(name)
        return True

    def _h_node_report_unc(self, v):
        self.node_report_unc = to_bool(v)
        return True

    def _h_stale_report_thresh(self, v):
        if not is_number(v):
            return False
        self.stale_report_thresh = float(v)
        return True

    def _h_stale_remove_thresh(self, v):
        if not is_number(v):
            return False
        self.stale_remove_thresh = float(v)
        return True

    def _h_vehicles_shape_scale(self, v):
        if not is_number(v):
            return False
        self.vehicles_shape_scale = min(5000.0, max(0.1, float(v)))
        return True

    def _h_vehicles_name_mode(self, v):
        mode = v.lower()
        if mode not in ("names", "names+mode", "names+shortmode", "names+auxmode", "names+depth", "off"):
            return False
        self.vehicles_name_mode = mode
        return True

    def _h_vehicles_active_color(self, v):
        if not is_color(v):
            return False
        self.vehicles_active_color = v
        return True

    def _h_vehicles_inactive_color(self, v):
        if not is_color(v):
            return False
        self.vehicles_inactive_color = v
        return True

    def _h_vehicles_name_color(self, v):
        if not is_color(v):
            return False
        self.vehicles_name_color = v
        return True

    def _h_vcolor(self, v):
        name, _, color = v.partition("=")
        if not name.strip() or not is_color(color.strip()):
            return False
        self.vcolors[name.strip().lower()] = color.strip()
        return True

    def _h_trails_length(self, v):
        if not is_number(v):
            return False
        self.trails_length = int(min(65000, max(0, float(v))))
        return True

    def _h_trails_seconds(self, v):
        if not is_number(v):
            return False
        self.trails_seconds = max(0.0, float(v))
        return True

    def _h_trails_point_size(self, v):
        if not is_number(v):
            return False
        self.trails_point_size = min(10.0, max(0.0, float(v)))
        return True

    def _h_trails_color(self, v):
        if not is_color(v):
            return False
        self.trails_color = v
        return True

    def _h_history_size(self, v):
        if not is_number(v):
            return False
        self.history_size = int(max(10, float(v)))
        return True

    def _h_ignore_name(self, v):
        self.ignore_names.extend(n.strip() for n in v.split(",") if n.strip())
        return True

    def _h_match_name(self, v):
        self.match_names.extend(n.strip() for n in v.split(",") if n.strip())
        return True

    # --- infocast ---

    def _h_appcast_viewable(self, v):
        self.appcast_viewable = to_bool(v, True)
        return True

    def _h_realmcast_channel(self, v):
        self.realmcast_channel = v
        return True

    def _h_watch_cluster(self, v):
        kv = dict(parse_kv(v))
        key = kv.get("key")
        variables = kv.get("vars", "")
        if not key:
            return False
        for wc in self.watch_clusters:
            if wc.key == key:
                target = wc
                break
        else:
            target = WatchClusterSpec(key)
            self.watch_clusters.append(target)
        for var in variables.split(":"):
            if var.strip() and var.strip() not in target.variables:
                target.variables.append(var.strip())
        return True

    def _realm_flag(name, flag=None, invert=False):
        def h(self, v):
            self.realm_flags[flag or name] = (not to_bool(v)) if invert else to_bool(v)
            return True
        return h

    # --- operator items ---

    def _h_scope(self, v):
        for var in (s.strip() for s in v.split(",")):
            if var and var not in self.scopes:
                self.scopes.append(var)
        return True

    def _handle_button(self, suffix, v):
        cell = button_cell(suffix)
        if cell is None:
            self.warn(f"Unhandled button 'button_{suffix.strip()}': use button_<row>x<col> or button_<n>")
            return False
        btn = self.buttons.get(cell)
        if btn is None:
            btn = Button(*cell)
            self.buttons[cell] = btn
        ok = True
        for field_ in parse_string_q(v, "#"):
            field_ = field_.strip()
            if not field_:
                continue
            if "=" not in field_:
                btn.label = field_
                continue
            var, val = field_.split("=", 1)
            var, val = var.strip(), val.strip()
            if not var:
                ok = False
                continue
            if var.lower() == "color":
                if is_color(val):
                    btn.color = val
                continue
            btn.posts.append((var, val))
        return ok

    def _h_action(self, v, divider=False):
        menu_key = ""
        pairs = []
        for field_ in parse_string_q(v, "#"):
            field_ = field_.strip()
            if not field_ or "=" not in field_:
                continue
            var, val = field_.split("=", 1)
            var, val = var.strip(), strip_quotes(val.strip())
            if var.lower() == "menu_key":
                menu_key = val
            elif var:
                pairs.append((var, val))
        if not pairs:
            return False
        for i, (var, val) in enumerate(pairs):
            self.actions.append(Action(var, val, menu_key, divider and i == 0))
        return True

    def _h_action_plus(self, v):
        return self._h_action(v, divider=True)

    def _handle_legacy_context(self, lk, v):
        side = "left" if lk.startswith("left") else "right"
        name = f"any_{side}"
        if "[" in lk and lk.endswith("]"):
            name = lk[lk.index("[") + 1:-1].strip()
            if not name:
                return False
        if "=" not in v:
            self.warn(f"Bad context post for '{lk}': {v}")
            return False
        var, val = v.split("=", 1)
        ctx = self.contexts.get(name) or Context(name=name, side=side)
        if not ctx.add_posts([(var.strip(), val.strip())]):
            self.warn(ctx.error)
            return False
        self.contexts[name] = ctx
        return True

    def _h_context(self, v):
        """context = name=<n>[, side=left|right][, confirm=true][, merge=true[, base=...]], post=VAR=val[, post=...]"""
        name = ""
        given = {}
        posts = []
        for k, val in kv_fields(v):
            if val is None:
                continue
            if k == "name":
                name = val
            elif k == "geometry":
                self.warn(f"context {name or v}: geometry= is not used; the macro in the post decides "
                          f"($[SEGLIST] line, $[POLYGON] polygon, $[RADIUS] circle, else the click)")
            elif k == "side":
                given["side"] = val.lower() if val.lower() in ("left", "right", "any") else "any"
            elif k in ("confirm", "merge"):
                given[k] = to_bool(val)
            elif k == "base":
                given["base"] = strip_braces(strip_quotes(val.strip()))
            elif k == "post":
                val = strip_braces(val.strip())
                if "=" not in val:
                    return False
                var, pv = val.split("=", 1)
                posts.append((var.strip(), strip_braces(pv.strip())))
        if not name or not posts:
            return False
        ctx = self.contexts.get(name) or Context(name=name)
        if not ctx.add_posts(posts):
            self.warn(ctx.error)
            return False
        for attr, val in given.items():
            setattr(ctx, attr, val)
        self.contexts[name] = ctx
        return True

    def _h_cmd(self, v):
        item = CmdItem(label="", var="")
        seen = set()
        for k, val in parse_kv(v, lower_keys=True):
            if val is None or k in seen:
                return False
            seen.add(k)
            if k == "label":
                item.label = val
            elif k == "var":
                item.var = val
            elif k == "sval":
                item.sval = strip_braces(val)
            elif k == "dval":
                if not is_number(val):
                    return False
                item.dval = float(val)
            elif k == "receivers":
                item.receivers = [r.strip() for r in val.split(":") if r.strip()]
            elif k == "color":
                if is_color(val):
                    item.color = val
            else:
                return False
        if not item.label or not item.var or not item.receivers:
            return False
        if (item.sval is None) == (item.dval is None):
            return False
        self.cmd_items.append(item)
        return True

    def _h_lclick_ix_start(self, v):
        if not is_number(v):
            return False
        self.lclick_ix_start = int(float(v))
        return True

    def _h_rclick_ix_start(self, v):
        if not is_number(v):
            return False
        self.rclick_ix_start = int(float(v))
        return True

    # --- posts ---

    def _h_mission_hash_var(self, v):
        self.mission_hash_var = v
        return True

    def _h_mhash_short_var(self, v):
        self.mhash_short_var = v
        return True

    def _pair(self, v):
        if "=" not in v:
            return None
        var, val = v.split("=", 1)
        var, val = var.strip(), val.strip()
        return (var, val) if var else None

    def _h_beat_flag(self, v):
        pair = self._pair(v)
        if not pair:
            return False
        self.beat_flags.append(pair)
        return True

    def _h_connection_posting(self, v):
        pair = self._pair(v)
        if not pair:
            return False
        self.connection_postings.append(pair)
        return True

    def _h_marker(self, v):
        self.markers.append(v)
        return True

    def _h_graph(self, v):
        """
        graph = title=Speed, vars=NAV_SPEED:DESIRED_SPEED, ylim=0:3, window=120, units=m/s
        graph = title=Speed, series={source=special@NODE_REPORT, sub_var=SPD, name=abe, label=abe}, ylim=0:3
        graph = type=ss, title=Track, x=NAV_X, y=NAV_Y, equal=true, window=600
        vars= lists plain variables; series= (repeatable) and x=/y= take a
        tracked-variable descriptor in braces, the same fields a dash line uses.
        """
        from umoos_c2.tracked import parse_tracked
        g = GraphSpec(id=f"g{len(self.graphs) + 1}")
        labels_given = False
        series_labels = []

        def descriptor(text):
            text = strip_braces(text.strip())
            if "=" not in text:
                return parse_tracked({"source": text})[0], ""
            fields = {k: (val or "").strip() for k, val in kv_fields(text)}
            t, _ = parse_tracked(fields)
            return t, fields.get("label", "")

        for k, val in kv_fields(v):
            if val is None:
                continue
            val = val.strip()
            if k == "type":
                if val.lower() not in GRAPH_TYPES:
                    return False
                g.type = val.lower()
            elif k in ("title", "units", "page", "id"):
                setattr(g, k, strip_quotes(val))
            elif k == "vars":
                for name in strip_braces(val).split(":"):
                    if not name.strip():
                        continue
                    t, _ = descriptor(name)
                    if t is None:
                        return False
                    g.series.append(t)
                    series_labels.append("")
            elif k == "series":
                t, label = descriptor(val)
                if t is None:
                    return False
                g.series.append(t)
                series_labels.append(label)
            elif k == "labels":
                g.labels = [s.strip() for s in strip_braces(val).split(":")]
                labels_given = True
            elif k == "colors":
                g.colors = [s.strip() for s in strip_braces(val).split(":") if is_color(s.strip())]
            elif k in ("x", "y"):
                t, _ = descriptor(val)
                if t is None:
                    return False
                setattr(g, k, t)
            elif k in ("ylim", "xlim"):
                if val.lower() == "auto":
                    setattr(g, k, None)
                    continue
                parts = val.split(":")
                if len(parts) != 2 or not all(is_number(p) for p in parts) or float(parts[0]) >= float(parts[1]):
                    return False
                setattr(g, k, (float(parts[0]), float(parts[1])))
            elif k == "window":
                if val.lower() in ("all", "0"):
                    g.window = 0.0
                elif is_number(val) and float(val) > 0:
                    g.window = float(val)
                else:
                    return False
            elif k in ("invert", "equal"):
                setattr(g, k, to_bool(val))
            else:
                return False
        if g.type == "ss":
            if not (g.x and g.y):
                return False
            g.series = [g.x, g.y]
        elif not g.series:
            return False
        if not labels_given and any(series_labels):
            g.labels = [lbl or t.key() for lbl, t in zip(series_labels, g.series)]
        if not g.title:
            g.title = " / ".join(t.key() for t in g.series) if g.type == "time" else f"{g.y.key()} vs {g.x.key()}"
        self.graphs.append(g)
        return True

    def _h_history_seconds(self, v):
        if not is_number(v) or float(v) <= 0:
            return False
        self.history_seconds = float(v)
        return True

    def _h_history_points(self, v):
        if not is_number(v) or float(v) < 100:
            return False
        self.history_points = int(float(v))
        return True

    def _h_history_file(self, v):
        v = strip_quotes(v).strip()
        self.history_file = v or "default"
        return True

    def _h_dash(self, v):
        """
        dash = type=slider, label=Speed, var=SURVEY_UPDATE:LOITER_UPDATE, val=speed=$[VAL],
               source=NAV_SPEED, min=0, max=3, step=0.1, init=2, units=m/s
        type: slider dial number text toggle select button. var: what it publishes
        (several names get the same value). source: what it tracks, with sub_var=
        for one k=v field and special@NODE_REPORT, sub_var=, name= for a node
        report (tracked.py). Optional: val (template, default $[VAL]; a button's
        val is its value), merge/base, min max step init, wrap, units, on/off,
        options, send=live, confirm.

        dash = type=plugin, name=lawnmower_survey, label=Survey, var=SURVEY_UPDATE
        A uDashFast plugin found by name (plugins.py); every key other than
        type, name and label is the plugin's settings.
        """
        w = DashWidget(id=f"d{len(self.dash) + 1}", type="")
        fields = kv_fields(v)
        if ("type", "plugin") in [(k, (val or "").strip().lower()) for k, val in fields]:
            return self._dash_plugin(w, fields)
        for k, val in kv_fields(v):
            if val is None:
                continue
            val = val.strip()
            if k == "type":
                w.type = val.lower()
            elif k == "var":
                w.var = strip_quotes(val)
                w.vars = [t.strip() for t in w.var.split(":") if t.strip()]
            elif k in ("label", "source", "sub_var", "name", "units", "on", "off", "id"):
                setattr(w, k, strip_quotes(val))
            elif k in ("val", "base"):
                setattr(w, k, strip_braces(strip_quotes(val)))
            elif k in ("min", "max", "step"):
                if not is_number(val):
                    return False
                setattr(w, k, float(val))
            elif k == "init":
                w.init = float(val) if is_number(val) else strip_quotes(val)
            elif k in ("wrap", "confirm", "merge"):
                setattr(w, k, to_bool(val))
            elif k == "options":
                w.options = [o.strip() for o in strip_braces(val).split(":") if o.strip()]
            elif k == "send":
                w.send = "live" if val.lower() == "live" else "release"
            else:
                return False
        if w.type not in DASH_TYPES or not w.vars:
            return False
        if w.merge and (w.type == "button" or "=" not in w.val):
            return False
        if w.type == "button" and "$[VAL]" in w.val:
            return False
        if w.source or w.sub_var or w.name:
            from umoos_c2.tracked import parse_tracked
            w.tracked, err = parse_tracked({"source": w.source, "sub_var": w.sub_var, "name": w.name})
            if err:
                return False
        if w.type in DASH_NUMERIC and w.type != "number" and (w.min is None or w.max is None or w.max <= w.min):
            return False
        if w.type == "select" and not w.options:
            return False
        if w.type == "number":
            if w.min is None:
                w.min = -1e12
            if w.max is None:
                w.max = 1e12
        if w.type in DASH_NUMERIC and w.step is None and w.min is not None and w.max is not None:
            span = w.max - w.min
            w.step = 1.0 if span >= 50 else 0.1
        self.dash.append(w)
        return True

    def _dash_plugin(self, w, fields):
        w.type = "plugin"
        for k, val in fields:
            if val is None:
                return False
            val = strip_braces(strip_quotes(val.strip()))
            if k == "type":
                continue
            if k == "name":
                w.plugin = val
            elif k == "label":
                w.label = val
            elif k == "id":
                w.id = val
            else:
                w.settings[k] = val
        if not w.plugin:
            return False
        self.dash.append(w)
        return True

    def _h_op_vertex(self, v):
        self.op_vertices.append(v)
        return True

    def _h_log_the_image(self, v):
        self.log_the_image = to_bool(v, False)
        return True

    def _h_grid_opaqueness(self, v):
        if not is_number(v):
            return False
        self.grid_opaqueness = min(1.0, max(0.0, float(v)))
        return True

    def _h_marker_scale(self, v):
        if not is_number(v) or float(v) <= 0:
            return False
        self.marker_scale = float(v)
        return True

    def _h_datum_size(self, v):
        if not is_number(v) or float(v) <= 0:
            return False
        self.datum_size = float(v)
        return True

    def _h_datum_color(self, v):
        if not is_color(v):
            return False
        self.datum_color = v
        return True

    _HANDLERS = {
        "web_bind": _h_web_bind, "web_port": _h_web_port, "operator_token": _h_operator_token,
        "allow_remote_operators": _h_allow_remote_operators, "frame_rate": _h_frame_rate,
        "operator_password": _h_operator_password, "fit_buffer": _h_fit_buffer,
        "theme": _h_theme, "theme_dark": _h_theme_dark, "theme_light": _h_theme_light,
        "font_sans": _h_font_sans, "font_mono": _h_font_mono,
        "open_browser": _h_open_browser, "local_operator": _h_local_operator, "show_images": _h_show_images,
        "fit_min_span": _h_fit_min_span, "device_position_var": _h_device_position_var,
        "start_view": _h_start_view, "start_zoom": _h_start_zoom,
        "basemap": _h_basemap, "overlay": _h_overlay,
        "image": _h_image, "tiff_file": _h_image, "tiff_file_b": _h_image,
        "scene3d": _h_scene3d, "vehicle_model": _h_vehicle_model,
        "modifier_key": _h_modifier_key, "position_source": _h_position_source,
        "node_report_variable": _h_node_report_variable, "node_report_unc": _h_node_report_unc,
        "stale_report_thresh": _h_stale_report_thresh, "stale_remove_thresh": _h_stale_remove_thresh,
        "vehicles_shape_scale": _h_vehicles_shape_scale, "vehicle_shape_scale": _h_vehicles_shape_scale,
        "vehicles_name_mode": _h_vehicles_name_mode,
        "vehicles_active_color": _h_vehicles_active_color,
        "vehicles_inactive_color": _h_vehicles_inactive_color,
        "vehicles_name_color": _h_vehicles_name_color, "vcolor": _h_vcolor,
        "trails_length": _h_trails_length, "trails_seconds": _h_trails_seconds,
        "trails_point_size": _h_trails_point_size, "trails_color": _h_trails_color,
        "history_size": _h_history_size,
        "ignore_name": _h_ignore_name, "match_name": _h_match_name,
        "appcast_viewable": _h_appcast_viewable, "infocast_viewable": _h_appcast_viewable,
        "realmcast_channel": _h_realmcast_channel, "watch_cluster": _h_watch_cluster,
        "realmcast_show_source": _realm_flag("show_source"),
        "realmcast_show_community": _realm_flag("show_community"),
        "realmcast_show_subscriptions": _realm_flag("show_subscriptions"),
        "realmcast_wrap_content": _realm_flag("wrap"),
        "realmcast_show_masked": _realm_flag("show_masked"),
        "realmcast_trunc_content": _realm_flag("trunc"),
        "realmcast_time_format_utc": _realm_flag("utc"),
        "scope": _h_scope, "action": _h_action, "action+": _h_action_plus,
        "context": _h_context, "cmd": _h_cmd,
        "lclick_ix_start": _h_lclick_ix_start, "rclick_ix_start": _h_rclick_ix_start,
        "mission_hash_var": _h_mission_hash_var, "mhash_short_var": _h_mhash_short_var,
        "beat_flag": _h_beat_flag, "connection_posting": _h_connection_posting,
        "marker": _h_marker, "view_marker": _h_marker, "op_vertex": _h_op_vertex,
        "log_the_image": _h_log_the_image, "grid_opaqueness": _h_grid_opaqueness, "marker_scale": _h_marker_scale,
        "datum_size": _h_datum_size, "datum_color": _h_datum_color,
        "dash": _h_dash, "graph": _h_graph, "history_seconds": _h_history_seconds,
        "history_points": _h_history_points, "history_file": _h_history_file,
    }

    # --- export ---

    def to_dict(self):
        """Everything the browser needs at hello time."""
        return {
            "frame_rate": self.frame_rate,
            "start_view": list(self.start_view) if self.start_view else None,
            "start_zoom": self.start_zoom,
            "basemaps": list(self.basemaps),
            "overlays": list(self.overlays),
            "modifier_key": self.modifier_key,
            "position_source": self.position_source,
            "theme": self.theme,
            "font_sans": self.font_sans,
            "font_mono": self.font_mono,
            "theme_dark": self.theme_dark,
            "theme_light": self.theme_light,
            "themes": dict(theme_catalog()),
            "fit_buffer": self.fit_buffer,
            "fit_min_span": self.fit_min_span,
            "device_position_var": self.device_position_var,
            "layers": {"datum": False, **self.layers},
            "grid_opaqueness": self.grid_opaqueness,
            "marker_scale": self.marker_scale,
            "datum": {"size": self.datum_size, "color": _css(self.datum_color)},
            "vehicles": {
                "shape_scale": self.vehicles_shape_scale,
                "name_mode": self.vehicles_name_mode,
                "active_color": _css(self.vehicles_active_color),
                "inactive_color": _css(self.vehicles_inactive_color),
                "name_color": _css(self.vehicles_name_color),
                "vcolors": {k: _css(v) for k, v in self.vcolors.items()},
                "stale_report_thresh": self.stale_report_thresh,
                "stale_remove_thresh": self.stale_remove_thresh,
            },
            "trails": {
                "length": self.trails_length, "seconds": self.trails_seconds,
                "point_size": self.trails_point_size, "color": _css(self.trails_color),
            },
            "appcast_viewable": self.appcast_viewable,
            "content_mode": self.content_mode,
            "realmcast_channel": self.realmcast_channel,
            "realm_flags": dict(self.realm_flags),
            "watch_clusters": [{"key": w.key, "vars": list(w.variables)} for w in self.watch_clusters],
            "scopes": list(self.scopes),
            "buttons": [self.buttons[i].to_dict() for i in sorted(self.buttons)],
            "actions": [a.to_dict() for a in self.actions],
            "contexts": [c.to_dict() for c in self.contexts.values()],
            "cmd_items": [c.to_dict() for c in self.cmd_items],
            "dash": [w.to_dict() for w in self.dash],
            "graphs": [g.to_dict() for g in self.graphs],
            "history_seconds": self.history_seconds,
            "warnings": list(self.warnings),
        }
