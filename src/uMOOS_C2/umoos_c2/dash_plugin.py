# >>> SPDX-LICENSE >>>
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Gander Robotics, Inc. Part of uMOOS_C2, owned by Gander Robotics, Inc.
# Plugin interface and example: MIT-licensed so plugins can use any license; see LICENSE.
# <<< SPDX-LICENSE <<<
"""
uDashFast plugins: one .py file, one DashPlugin subclass, found by name.

    dash = type=plugin, name=lawnmower_survey, label=Survey, var=SURVEY_UPDATE

plugins.py finds <name>.py (mission plugins/, then lib/umoos_c2_plugins/ of
every tree whose bin/ is on PATH, then uMOOS_C2's own). `uMOOS_C2
--GenDashPlugin Name` writes a new one with its CMakeLists.txt. Every key
other than type, name and label is passed to the plugin as its settings
(strings, keys lower case). The plugin lays out a grid of items, keyed "<row>x<col>"
from 1 at the top left, each with an optional span="<rows>x<cols>". Handlers
return posts as [(var, value)]; uMOOS_C2 does the posting, so operator-only
access, src_aux and the operator log apply. All plugin methods run on the
MOOS thread.

Values: Slider, Dial and Number give floats, Text and Select strings, Toggle
bools. A post value that is a float or int is posted as a double, a bool as
"true"/"false", anything else as a string.

track="VAR" shows VAR's latest value in a control; track="VAR:field" shows
one field of a k=v string. A live control keeps following VAR after the
operator moves it; a form control follows VAR until the operator edits it,
and again after a button press.

The operator's mouse (pointer.py): ctx.cursor, ctx.last_click and
ctx.last_right_click are Points (lat, lon, local_x, local_y, canvas_*,
window_*, zoom, m_per_px, hit) or None. on_click(button, point) sees every
map click. captures = {"center": {"x": "local_x", "y": "local_y"}} puts
"<label>: set center" in the map's right-click menu; picking it writes those
Point fields into those controls, as if the operator had typed them. A
capture names controls of the first layout; after a re-layout, those not
in the current layout are skipped.

ctx.to_xy(lat, lon) and ctx.to_latlon(x, y) convert through the mission's
local frame (LatOrigin/LongOrigin); both return None without one.

Re-layout: a handler calls self.relayout(); when it returns, layout() runs
again and the browser redraws the panel. A control keeps its value by name
across re-layouts, including through layouts that do not show it. layout() can read the plugin's own state, so
one panel can show different controls for different modes.
"""

import importlib.util
import math
import inspect
import os
import re
from abc import ABC, abstractmethod

from umoos_c2.pointer import FIELD_NAMES

API_VERSION = 1
CELL = re.compile(r"^(\d+)x(\d+)$")


def _cell(text, what):
    m = CELL.match(str(text).strip())
    if not m or int(m.group(1)) < 1 or int(m.group(2)) < 1:
        raise ValueError(f"{what} {text!r} is not <row>x<col>")
    return int(m.group(1)), int(m.group(2))


# ---------------------------------------------------------------- items

class Item:
    kind = ""

    def __init__(self, span="1x1"):
        self.span = _cell(span, "span")

    def to_dict(self):
        return {"kind": self.kind, "span": list(self.span)}


class Label(Item):
    kind = "label"

    def __init__(self, text, align="left", span="1x1"):
        super().__init__(span)
        self.text, self.align = str(text), align

    def to_dict(self):
        return {**super().to_dict(), "text": self.text, "align": self.align}


class Status(Item):
    """The plugin's self.status line."""
    kind = "status"


class Preview(Item):
    """The text preview(values) returns, refreshed as the operator edits."""
    kind = "preview"


class Button(Item):
    kind = "button"

    def __init__(self, name, label, confirm=False, color="", span="1x1"):
        super().__init__(span)
        self.name, self.label, self.confirm, self.color = name, str(label), bool(confirm), color

    def to_dict(self):
        return {**super().to_dict(), "name": self.name, "label": self.label, "confirm": self.confirm,
                "color": self.color}


class Control(Item):
    value_type = str

    def __init__(self, name, init=None, track=None, live=False, span="1x1"):
        super().__init__(span)
        self.name, self.init, self.live = name, init, bool(live)
        self.track = None
        if track:
            var, _, field = str(track).partition(":")
            self.track = (var.strip(), field.strip())

    def coerce(self, value):
        return self.value_type(value)

    def to_dict(self):
        return {**super().to_dict(), "name": self.name, "init": self.init, "live": self.live,
                "track": ":".join(p for p in self.track if p) if self.track else None}


class _Ranged(Control):
    value_type = float

    def __init__(self, name, min=None, max=None, step=None, units="", init=None, track=None, live=False, span="1x1"):
        super().__init__(name, init, track, live, span)
        self.min, self.max, self.step, self.units = min, max, step, units

    def coerce(self, value):
        v = float(value)
        if self.min is not None:
            v = max(float(self.min), v)
        if self.max is not None:
            v = min(float(self.max), v)
        return v

    def to_dict(self):
        return {**super().to_dict(), "min": self.min, "max": self.max, "step": self.step, "units": self.units}


class Slider(_Ranged):
    kind = "slider"

    def __init__(self, name, min, max, step=1.0, units="", init=None, track=None, live=False, span="1x1"):
        super().__init__(name, min, max, step, units, min if init is None else init, track, live, span)


class Dial(_Ranged):
    kind = "dial"

    def __init__(self, name, min, max, step=1.0, wrap=False, units="", init=None, track=None, live=False, span="1x1"):
        super().__init__(name, min, max, step, units, min if init is None else init, track, live, span)
        self.wrap = bool(wrap)

    def coerce(self, value):
        if not self.wrap:
            return super().coerce(value)
        lo, hi = float(self.min), float(self.max)
        return lo + (float(value) - lo) % (hi - lo)

    def to_dict(self):
        return {**super().to_dict(), "wrap": self.wrap}


class Number(_Ranged):
    kind = "number"

    def __init__(self, name, min=None, max=None, step=None, units="", init=0.0, track=None, live=False, span="1x1"):
        super().__init__(name, min, max, step, units, init, track, live, span)


class Text(Control):
    kind = "text"

    def __init__(self, name, placeholder="", init="", max_len=None, track=None, live=False, span="1x1"):
        super().__init__(name, init, track, live, span)
        self.placeholder, self.max_len = placeholder, max_len

    def coerce(self, value):
        s = str(value)
        return s[:self.max_len] if self.max_len else s

    def to_dict(self):
        return {**super().to_dict(), "placeholder": self.placeholder, "max_len": self.max_len}


class Select(Control):
    kind = "select"

    def __init__(self, name, options, init=None, track=None, live=False, span="1x1"):
        options = [str(o) for o in options]
        super().__init__(name, options[0] if init is None and options else init, track, live, span)
        self.options = options

    def coerce(self, value):
        s = str(value)
        if s not in self.options:
            raise ValueError(f"{s!r} is not one of {self.options}")
        return s

    def to_dict(self):
        return {**super().to_dict(), "options": self.options}


class Toggle(Control):
    kind = "toggle"
    value_type = bool

    def __init__(self, name, label="", init=False, track=None, live=False, span="1x1"):
        super().__init__(name, bool(init), track, live, span)
        self.label = label

    def coerce(self, value):
        if isinstance(value, str):
            return value.strip().lower() in ("true", "1", "on", "yes")
        return bool(value)

    def to_dict(self):
        return {**super().to_dict(), "label": self.label}


# ---------------------------------------------------------------- plugin base

class Context:
    """What a plugin may read about the running app: read-only, posting is by return value."""

    def __init__(self, app_name="", community="", active_vname="", moos_time=None, pointer=None, frame=None):
        self.app_name, self.community = app_name, community
        self._active = active_vname if callable(active_vname) else (lambda: active_vname)
        self._now = moos_time or (lambda: 0.0)
        self._pointer = pointer
        self._frame = frame if callable(frame) else (lambda: frame)

    def to_xy(self, lat, lon):
        """Local x, y [m] of a lat/lon in the mission's frame (LatOrigin/LongOrigin); None without one."""
        f = self._frame()
        return tuple(f.to_xy(lat, lon)) if f else None

    def to_latlon(self, x, y):
        """Lat/lon of a local x, y [m] in the mission's frame; None without one."""
        f = self._frame()
        return tuple(f.to_latlon(x, y)) if f else None

    @property
    def active_vname(self):
        return self._active() or ""

    @property
    def cursor(self):
        return self._pointer.cursor if self._pointer else None

    @property
    def last_click(self):
        return self._pointer.left if self._pointer else None

    @property
    def last_right_click(self):
        return self._pointer.right if self._pointer else None

    def moos_time(self):
        return self._now()


class DashPlugin(ABC):
    """Subclass this, once per file. Set title and grid; implement layout() and the handlers you need."""

    title = ""
    grid = (1, 1)            # (rows, cols)
    subscribe = ()           # extra variables for on_mail; tracked variables are delivered too
    captures = {}            # {"name": {"control": "point field"}}: right-click menu entries

    def __init__(self, settings, ctx):
        self.settings = dict(settings)
        self.ctx = ctx
        self.status = ""
        self._relayout = False

    def relayout(self):
        """Ask for layout() to run again once the current handler returns."""
        self._relayout = True

    @abstractmethod
    def layout(self, settings):
        """{"<row>x<col>": item, ...}"""

    def on_change(self, name, value, values):
        """A live control moved. Return posts or None."""
        return None

    def on_button(self, name, values):
        """A button was pressed. Return posts or None."""
        return None

    def on_mail(self, var, value):
        """A subscribed or tracked variable arrived (str or float)."""

    def on_click(self, button, point):
        """The operator clicked the map ("left" or "right"). Nothing is posted from here."""

    def preview(self, values):
        """Text for a Preview item."""
        return ""


# ---------------------------------------------------------------- loading and the panel model

class PluginError(Exception):
    pass


def load_plugin_class(path):
    """The single DashPlugin subclass defined in the file at path."""
    if not os.path.isfile(path):
        raise PluginError(f"plugin file not found: {path}")
    mod_name = "umc2_plugin_" + re.sub(r"\W", "_", os.path.abspath(path))
    spec = importlib.util.spec_from_file_location(mod_name, path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as e:
        raise PluginError(f"{os.path.basename(path)}: {type(e).__name__}: {e}") from e
    found = [c for c in vars(module).values()
             if inspect.isclass(c) and issubclass(c, DashPlugin) and c is not DashPlugin
             and c.__module__ == mod_name]
    if len(found) != 1:
        raise PluginError(f"{os.path.basename(path)}: expected one DashPlugin subclass, found {len(found)}")
    return found[0]


class Panel:
    """One dash = type=plugin line: the plugin instance, its laid-out items and current values."""

    def __init__(self, path, settings, ctx):
        self.path = path
        cls = load_plugin_class(path)
        try:
            self.plugin = cls(settings, ctx)
        except Exception as e:
            raise PluginError(f"{cls.__name__}(): {type(e).__name__}: {e}") from e
        self.rev = 0
        self.values, self.dirty, self._stash = {}, set(), {}
        self._build()
        self.captures = {}
        for cap, fields in dict(self.plugin.captures).items():
            for ctl, f in dict(fields).items():
                if ctl not in self.controls:
                    raise PluginError(f"capture {cap!r}: no control named {ctl!r}")
                if f not in FIELD_NAMES:
                    raise PluginError(f"capture {cap!r}: {f!r} is not one of {', '.join(FIELD_NAMES)}")
            self.captures[str(cap)] = dict(fields)

    def _build(self):
        """Run layout() and place its items; a control keeps its value by name, also through layouts without it."""
        rows, cols = self.plugin.grid
        try:
            layout = self.plugin.layout(self.plugin.settings)
        except Exception as e:
            raise PluginError(f"layout(): {type(e).__name__}: {e}") from e
        items, controls, buttons = {}, {}, {}
        taken = {}
        for key, item in layout.items():
            r, c = _cell(key, "cell")
            if not isinstance(item, Item):
                raise PluginError(f"cell {key}: {item!r} is not a dash item")
            dr, dc = item.span
            if r + dr - 1 > rows or c + dc - 1 > cols:
                raise PluginError(f"cell {key} span {dr}x{dc} runs outside the {rows}x{cols} grid")
            for i in range(r, r + dr):
                for j in range(c, c + dc):
                    if (i, j) in taken:
                        raise PluginError(f"cell {key} overlaps {taken[(i, j)]} at {i}x{j}")
                    taken[(i, j)] = key
            name = getattr(item, "name", None)
            if name is not None:
                if name in controls or name in buttons:
                    raise PluginError(f"name {name!r} is used twice")
                (buttons if isinstance(item, Button) else controls)[name] = item
            items[(r, c)] = item
        self._stash.update(self.values)
        self.items, self.controls, self.buttons = items, controls, buttons
        self.values = {n: (self._stash[n] if n in self._stash else (ctl.coerce(ctl.init) if ctl.init is not None else None))
                       for n, ctl in controls.items()}
        self.dirty &= set(controls)
        self.rev += 1

    def _after(self):
        """Rebuild if a handler asked for it."""
        if getattr(self.plugin, "_relayout", False):
            self.plugin._relayout = False
            self._build()

    # what to register: subscribe plus tracked variables
    def variables(self):
        names = list(self.plugin.subscribe)
        names += [ctl.track[0] for ctl in self.controls.values() if ctl.track]
        return list(dict.fromkeys(names))

    def change(self, name, value):
        """Operator input on a control. Returns posts (live) or []."""
        ctl = self.controls[name]
        self.values[name] = ctl.coerce(value)
        if not ctl.live:
            self.dirty.add(name)
            return []
        try:
            return _posts(self.plugin.on_change(name, self.values[name], dict(self.values)))
        finally:
            self._after()

    def press(self, name):
        if name not in self.buttons:
            raise KeyError(name)
        try:
            posts = _posts(self.plugin.on_button(name, dict(self.values)))
        finally:
            self._after()
        self.dirty.clear()
        return posts

    def capture(self, name, point):
        """Write a point's fields into the capture's controls, as an operator edit."""
        if name not in self.captures:
            raise KeyError(name)
        for ctl, f in self.captures[name].items():
            if ctl not in self.controls:
                continue
            v, step = getattr(point, f), getattr(self.controls[ctl], "step", None)
            if step:
                v = round(round(v / float(step)) * float(step), _decimals(float(step)))
            self.values[ctl] = self.controls[ctl].coerce(v)
            self.dirty.add(ctl)

    def click(self, button, point):
        try:
            self.plugin.on_click(button, point)
        finally:
            self._after()

    def mail(self, var, value):
        for name, ctl in self.controls.items():
            if ctl.track and ctl.track[0] == var and (ctl.live or name not in self.dirty):
                v = _field(value, ctl.track[1]) if ctl.track[1] else value
                if v is not None:
                    try:
                        self.values[name] = ctl.coerce(v)
                    except (TypeError, ValueError):
                        pass
        try:
            self.plugin.on_mail(var, value)
        finally:
            self._after()

    def preview(self):
        return str(self.plugin.preview(dict(self.values)) or "")

    def to_dict(self):
        rows, cols = self.plugin.grid
        return {"title": self.plugin.title, "grid": [rows, cols], "api": API_VERSION, "rev": self.rev,
                "captures": list(self.captures),
                "items": [{"cell": [r, c], **item.to_dict()} for (r, c), item in sorted(self.items.items())]}

    def state(self):
        return {"values": dict(self.values), "status": str(self.plugin.status or ""), "preview": self.preview(),
                "rev": self.rev}


def _decimals(step):
    """Decimal places to keep when snapping to step: the step's own, plus two."""
    return max(0, -math.floor(math.log10(abs(step)))) + 2 if step else 6


def _field(text, key):
    for part in str(text).split(","):
        k, _, v = part.partition("=")
        if k.strip() == key:
            return v.strip()
    return None


def _posts(result):
    if not result:
        return []
    out = []
    for var, value in result:
        if isinstance(value, bool):
            value = "true" if value else "false"
        elif isinstance(value, int):
            value = float(value)
        out.append((str(var), value))
    return out
