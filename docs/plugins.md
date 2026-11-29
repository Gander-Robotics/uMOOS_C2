# Writing uDashFast plugins

A `dash =` line makes one control. When a panel needs more, such as a form
that builds one message from several fields, a preview of what will be
sent, or a Send button, write a **plugin**: one Python file with one
`DashPlugin` subclass. It takes one `dash = type=plugin, ...` line and
fills its row in uDashFast with a grid of controls.

## Plugins are yours

Plugins are exempt from uMOOS_C2's AGPL. You choose the license of your
plugin, open or closed, and keep it in your own repository or mission
folder; it never has to be contributed back. The plugin interface
(`umoos_c2/dash_plugin.py`), the generator templates and the example
plugin are MIT-licensed. See `LICENSE` for the exact terms.

## 1. Generate

From the `src/` folder of your own MOOS tree (or anywhere):

```
uMOOS_C2 --GenDashPlugin GotoPoint "Jane Doe"
```

The class name is CamelCase; the plugin name is its snake_case form. This
writes:

```
goto_point/goto_point.py      the plugin: edit this
goto_point/CMakeLists.txt     copies it into <tree>/lib/umoos_c2_plugins/ on every build
```

The generated file is a working plugin (a slider and a Send button) with
an MIT header naming the author. Change the license line if you need to.

## 2. Edit

A plugin lays out a grid of items and returns posts from its handlers.
This one sends the vehicle to a point at a speed. Right clicking the
map fills in the point.

```python
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Jane Doe
from umoos_c2.dash_plugin import DashPlugin, Label, Number, Slider, Button, Preview, Status


class GotoPoint(DashPlugin):
    title = "Go to point"
    grid = (5, 3)
    captures = {"target": {"x": "local_x", "y": "local_y"}}

    def __init__(self, settings, ctx):
        super().__init__(settings, ctx)
        self.update = self.settings.get("update", "WAYPOINT_UPDATE")
        self.mode = self.settings.get("mode", "AUTONOMY_MODE")

    def layout(self, settings):
        return {
            "1x1": Label("x, y (m)"),
            "1x2": Number("x", step=1, units="m"),
            "1x3": Number("y", step=1, units="m"),
            "2x1": Label("Speed"),
            "2x2": Slider("speed", 0, 3, step=0.1, units="m/s", init=1.5, track="NAV_SPEED", span="1x2"),
            "3x1": Preview(span="1x3"),
            "4x1": Status(span="1x3"),
            "5x3": Button("go", "Go", confirm=True, color="light_green"),
        }

    def posts(self, values):
        point = f"points={values['x']:g},{values['y']:g} # speed={values['speed']:g}"
        return [(self.update, point), (self.mode, "GOTO")]

    def preview(self, values):
        return "\n".join(f"{var} = {val}" for var, val in self.posts(values))

    def on_button(self, name, values):
        if name == "go":
            self.status = f"sent to {values['x']:g}, {values['y']:g}"
            return self.posts(values)
```

What it does:

- `layout()` places items by `"<row>x<col>"`, rows and columns from 1;
  `span="1x2"` covers two columns.
- The speed slider starts at the vehicle's current `NAV_SPEED` and
  follows it until the operator moves it.
- `captures` adds "Go to: set target" to the map's right-click menu.
  Picking it writes the clicked point's local x and y into the two number
  fields. Nothing is sent until the operator presses Go.
- `preview()` shows the exact posts as the operator edits; Go asks for
  confirmation, then returns the posts. uMOOS_C2 sends them.

## 3. Check it without a mission

`--check-plugin` and `--plugins` search the same places uMOOS_C2 does,
starting from the current folder (step 4), so the file has to be in one of
them. The quickest way is a `plugins/` folder:

```
mkdir -p plugins && cp goto_point/goto_point.py plugins/
uMOOS_C2 --check-plugin goto_point update=WAYPOINT_UPDATE
uMOOS_C2 --plugins
```

`--check-plugin` loads the plugin with those settings and prints its
grid, what it tracks, and its preview:

```
goto_point  (Go to point, 5x3)  /path/to/plugins/goto_point.py
  1x1    label    1x1   x, y (m)
  1x2    number   1x1   x = 0.0
  1x3    number   1x1   y = 0.0
  2x1    label    1x1   Speed
  2x2    slider   1x2   speed = 1.5  (tracks NAV_SPEED)
  ...
  watches:  NAV_SPEED
  preview:  WAYPOINT_UPDATE = points=0,0 # speed=1.5
            AUTONOMY_MODE = GOTO
```

Load errors are reported here and in the uMOOS_C2 appcast: overlapping
items, cells outside the grid, duplicate names.

## 4. Load it in a mission

uMOOS_C2 finds `<name>.py` in this order; the first match wins:

1. `<mission>/plugins/<name>.py`: drop the file in; no build needed. Good
   for a panel that belongs to one mission.
2. `<tree>/lib/umoos_c2_plugins/<name>.py` for every `<tree>/bin` on
   `PATH`, the same way pAntler finds apps. Good for a panel shared by
   several missions.
3. `umoos_c2/plugins/` inside uMOOS_C2, if that folder exists. None ship.

For option 2, keep the generated folder in your tree's `src/` and add it
to the CMake file one level up:

```
ADD_SUBDIRECTORY(goto_point)
```

Then build the tree. The plugin's CMake file copies it to
`${LIBRARY_OUTPUT_PATH}/umoos_c2_plugins/`, which is `<tree>/lib/` in a
standard MOOS-IvP tree. Rebuild after every edit, since the build copies
the file. `uMOOS_C2 --plugins`, run from the mission folder, shows which
copy wins and which copies it hides.

Then add the line to the mission's `ProcessConfig = uMOOS_C2` block:

```
dash = type=plugin, name=goto_point, label=Go to, update=WAYPOINT_UPDATE_ABE, mode=AUTONOMY_MODE_ABE
```

`type`, `name` and `label` are for uMOOS_C2. Every other key reaches the
plugin as `self.settings`: strings, keys in lower case. Values with commas
go in braces, `init={a=1,b=2}`. The panel appears in uDashFast (`x`).

## 5. Test it

`Panel` loads a plugin file the way uMOOS_C2 does and drives it without
MOOS, for pytest or a quick script:

```python
from umoos_c2.dash_plugin import Panel, Context

panel = Panel("goto_point/goto_point.py", {"update": "WAYPOINT_UPDATE"}, Context())
panel.change("x", 120)
panel.change("y", -40)
assert panel.press("go") == [("WAYPOINT_UPDATE", "points=120,-40 # speed=1.5"),
                             ("AUTONOMY_MODE", "GOTO")]
```

`panel.change(name, value)`, `panel.mail(var, value)`,
`panel.press(button)`, `panel.capture(name, point)` and
`panel.preview()` cover the handlers. `src/uMOOS_C2/tests/test_dash_plugin.py`
has more.

## Reference

Import only from `umoos_c2.dash_plugin`; it is the whole interface.

### The class

| Member | Meaning |
|---|---|
| `title = "..."` | Panel title |
| `grid = (rows, cols)` | Grid size |
| `subscribe = ("VAR", ...)` | Extra MOOS variables delivered to `on_mail` |
| `captures = {"name": {"x": "local_x", "y": "local_y"}}` | Adds "<label>: set name" to the right-click menu; picking it writes those point fields into those controls, rounded to each control's step |
| `self.settings` | The `dash =` line's extra keys (dict of str) |
| `self.ctx` | Read-only app context (below) |
| `self.status` | Text shown by a `Status()` item |
| `self.relayout()` | Run `layout()` again after the current handler returns |

### Methods

| Method | Called when | Returns |
|---|---|---|
| `layout(self, settings)` (required) | At load and after `relayout()` | `{"<row>x<col>": item, ...}` |
| `on_button(self, name, values)` | A `Button` was pressed | Posts or `None` |
| `on_change(self, name, value, values)` | A `live=True` control moved | Posts or `None` |
| `on_mail(self, var, value)` | A subscribed or tracked variable arrived (str or float) | Nothing |
| `on_click(self, button, point)` | The operator clicked the map (`"left"` or `"right"`) | Nothing; this hook never posts |
| `preview(self, values)` | The operator edited a control | Text for a `Preview()` item |

`values` is a dict of every control's current value by name.

**Posts** are a list of `(variable, value)` pairs. A float or int is
posted as a double, a bool as `"true"` / `"false"`, anything else as a
string. uMOOS_C2 does the posting, so only operators can trigger a post,
every post carries the device in its source-aux, and every post appears in
the operator log. A plugin never posts any other way.

### Items

Every item takes `span="<rows>x<cols>"` (default `"1x1"`).

| Item | Constructor | Value |
|---|---|---|
| `Label` | `Label(text, align="left")` | none |
| `Text` | `Text(name, placeholder="", init="", max_len=None, track=None, live=False)` | str |
| `Select` | `Select(name, options, init=None, track=None, live=False)` | str |
| `Number` | `Number(name, min=None, max=None, step=None, units="", init=0.0, track=None, live=False)` | float |
| `Slider` | `Slider(name, min, max, step=1.0, units="", init=None, track=None, live=False)` | float |
| `Dial` | `Dial(name, min, max, step=1.0, wrap=False, units="", init=None, track=None, live=False)` | float |
| `Toggle` | `Toggle(name, label="", init=False, track=None, live=False)` | bool |
| `Button` | `Button(name, label, confirm=False, color="")` | calls `on_button` |
| `Preview` | `Preview()` | shows `preview(values)` |
| `Status` | `Status()` | shows `self.status` |

- `track="VAR"` fills the control from VAR's latest value;
  `track="VAR:field"` from one field of a `k=v,k=v` string.
- A form control (the default) follows its tracked variable until the
  operator edits it, and again after a button press.
- A `live=True` control keeps following and calls `on_change` as the
  operator moves it, for posting while dragging.

### The context (`self.ctx`, read only)

| Member | Meaning |
|---|---|
| `ctx.active_vname` | The vehicle selected on the map |
| `ctx.moos_time()` | MOOS time now |
| `ctx.to_xy(lat, lon)`, `ctx.to_latlon(x, y)` | Convert through the mission's local frame; `None` without LatOrigin/LongOrigin |
| `ctx.cursor`, `ctx.last_click`, `ctx.last_right_click` | Points or `None`, with `lat`, `lon`, `local_x`, `local_y`, `canvas_*`, `window_*`, `zoom`, `m_per_px`, `hit` |

### Rules

- Plugin methods run on the MOOS thread. Do not block: no sleeps, network
  calls or long computation in a handler.
- Keep state on `self`. `layout()` may read it to show different controls
  in different modes; call `self.relayout()` after changing mode.
- The server holds the values. Every browser shows the same form, and an
  edit on one device appears on the others.
- One `DashPlugin` subclass per file; the file name is the plugin name.
- Use MOOS units (meters, m/s, degrees) in labels.

## A larger example

`src/dash_plugins/lawnmower_survey/lawnmower_survey.py` builds a whole
BHV_Waypoint lawnmower: settings, tracking a survey variable field by
field, a preview with the lane count and time, a capture from the map, and
an outline drawn on the map with `VIEW_POLYGON` before anything is sent.
`missions/02_c2_single` uses it.
