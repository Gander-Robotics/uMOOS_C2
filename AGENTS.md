# AGENTS.md

Instructions for AI coding agents working with uMOOS_C2. Read this before
writing a plugin or changing uMOOS_C2.

## First choice: write a plugin, not a change to uMOOS_C2

Most new panels, forms and controls belong in a **dash plugin**: one Python
file with one `DashPlugin` subclass, found by name at run time.

- Plugins are exempt from uMOOS_C2's AGPL. The author picks any license, open
  or closed (see `LICENSE`).
- Keep plugins in your own repository or mission folder. Do not add them to
  this repository unless asked to.
- Change uMOOS_C2 itself only when a plugin cannot do the job. Those changes
  are AGPL and follow "Changing uMOOS_C2" below.

## Make a plugin

```
uMOOS_C2 --GenDashPlugin RangeCheck "Your Name"   # CamelCase class name
```

This writes `range_check/` in the current folder:

```
range_check/range_check.py     the plugin: edit this
range_check/CMakeLists.txt     copies it into <tree>/lib/umoos_c2_plugins/ on build
```

`--GenDashPlugin` is the only generator. The generated file has an MIT header
with the author's name; change the license if you need to.

Check it without a mission. `--check-plugin` searches the same places
uMOOS_C2 does (below), starting from the current folder, so put the file in
one of them first:

```
mkdir -p plugins && cp range_check/range_check.py plugins/
uMOOS_C2 --check-plugin range_check var=DESIRED_SPEED   # loads it, prints the grid and preview
uMOOS_C2 --plugins                                      # what is visible from this folder, in search order
```

## Load a plugin

uMOOS_C2 finds `<name>.py` in this order; the first match wins:

1. `<mission>/plugins/<name>.py`: drop the file in; no build needed.
2. `<tree>/lib/umoos_c2_plugins/<name>.py` for every `<tree>/bin` on `PATH`.
   Add `ADD_SUBDIRECTORY(range_check)` to the tree's CMake (for example
   `src/dash_plugins/CMakeLists.txt`) and build the tree.
3. `umoos_c2/plugins/` inside uMOOS_C2, if that folder exists (none ship).

Then add a line to the mission's `ProcessConfig = uMOOS_C2` block:

```
dash = type=plugin, name=range_check, label=Range check, var=DESIRED_SPEED
```

`type`, `name` and `label` are for uMOOS_C2. Every other key reaches the
plugin as `self.settings` (strings, keys lower case). Values with commas go
in braces: `init={a=1,b=2}`. The panel appears in uDashFast (key `x`).

## What a plugin can use

Import only from `umoos_c2.dash_plugin`. It is the whole plugin interface
and is MIT-licensed.

```python
from umoos_c2.dash_plugin import (DashPlugin, Label, Text, Select, Number,
                                  Slider, Dial, Toggle, Button, Preview, Status)
```

### The class

| Member | Meaning |
|---|---|
| `title = "..."` | Panel title |
| `grid = (rows, cols)` | Grid size |
| `subscribe = ("VAR", ...)` | Extra MOOS variables delivered to `on_mail` |
| `captures = {"center": {"x": "local_x", "y": "local_y"}}` | Adds "<label>: set center" to the map's right-click menu; picking it writes those click fields into those controls |
| `self.settings` | The `dash =` line's extra keys (dict of str) |
| `self.ctx` | Read-only app context (below) |
| `self.status` | Text shown by a `Status()` item |
| `self.relayout()` | Run `layout()` again after the current handler returns |

### Methods to implement

| Method | When | Returns |
|---|---|---|
| `layout(self, settings)` (required) | At load and after `relayout()` | `{"<row>x<col>": item, ...}`, rows and columns from 1 |
| `on_button(self, name, values)` | A `Button` was pressed | Posts or `None` |
| `on_change(self, name, value, values)` | A `live=True` control moved | Posts or `None` |
| `on_mail(self, var, value)` | A subscribed or tracked variable arrived (str or float) | Nothing |
| `on_click(self, button, point)` | The operator clicked the map (`"left"` or `"right"`) | Nothing; this hook never posts |
| `preview(self, values)` | The operator edited a control | Text for a `Preview()` item |

`values` is a dict of every control's current value by name.

**Posting:** return a list of `(variable, value)` pairs. A float or int is
posted as a double, a bool as `"true"`/`"false"`, anything else as a string.
uMOOS_C2 does the posting, so only operators can trigger it and every post
appears in the operator log. Never post any other way.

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

- `track="VAR"` shows VAR's latest value in the control. `track="VAR:field"`
  shows one field of a `k=v,k=v` string.
- A `live=True` control keeps following VAR after the operator moves it and
  calls `on_change` as it moves.
- A form control (the default) follows VAR until the operator edits it, and
  again after a button press.

### The context (`self.ctx`, read only)

| Member | Meaning |
|---|---|
| `ctx.active_vname` | The vehicle the operator has selected |
| `ctx.moos_time()` | MOOS time now |
| `ctx.to_xy(lat, lon)`, `ctx.to_latlon(x, y)` | Convert through the mission's local frame; `None` without LatOrigin/LongOrigin |
| `ctx.cursor`, `ctx.last_click`, `ctx.last_right_click` | Points or `None`: `lat`, `lon`, `local_x`, `local_y`, `canvas_*`, `window_*`, `zoom`, `m_per_px`, `hit` |

### Rules

- All plugin methods run on the MOOS thread. Do not block: no sleeps, no
  network calls, no long computation in a handler.
- Keep state on `self`; `layout()` may read it to show different controls in
  different modes (call `self.relayout()` after changing mode).
- Use MOOS units (meters, m/s, degrees) and US spelling in labels.
- One `DashPlugin` subclass per file; the file name is the plugin name.

## Minimal example

```python
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Your Name
from umoos_c2.dash_plugin import DashPlugin, Label, Slider, Button, Preview, Status


class RangeCheck(DashPlugin):
    title = "Range check"
    grid = (4, 3)

    def __init__(self, settings, ctx):
        super().__init__(settings, ctx)
        self.var = self.settings.get("var", "DESIRED_SPEED")

    def layout(self, settings):
        return {
            "1x1": Label("Speed"),
            "1x2": Slider("speed", 0, 3, step=0.1, units="m/s", init=1.0, track=self.var, span="1x2"),
            "2x1": Preview(span="1x3"),
            "3x1": Status(span="1x3"),
            "4x3": Button("send", "Send", color="light_green"),
        }

    def preview(self, values):
        return f"{self.var} = {values['speed']:g}"

    def on_button(self, name, values):
        if name == "send":
            self.status = f"posted {self.var} = {values['speed']:g}"
            return [(self.var, values["speed"])]
```

A larger example is `src/dash_plugins/lawnmower_survey/lawnmower_survey.py`
(settings, tracking, a preview, captures from the map, and an outline drawn
with `VIEW_POLYGON`).

## Test a plugin

```python
from umoos_c2.dash_plugin import Panel, Context
panel = Panel("range_check/range_check.py", {"var": "X"}, Context())
assert panel.press("send") == [("X", 1.0)]
```

`Panel` loads the file the way uMOOS_C2 does; `panel.change(name, value)`,
`panel.mail(var, value)` and `panel.press(button)` drive it. See
`src/uMOOS_C2/tests/test_dash_plugin.py`.

## Changing uMOOS_C2

- Layout: `src/uMOOS_C2/umoos_c2/` holds the backend (`app.py`, `config.py`,
  `world.py`, `server.py`, `protocol.py`) and the browser client
  (`static/`, vanilla ES modules, no bundler).
- Every source file starts with the `>>> SPDX-LICENSE >>>` block; keep it,
  and add it to new files (copy it from a neighbor).
- Build and test before proposing a change:

  ```
  ./build.sh
  cd src/uMOOS_C2 && python -m pytest tests
  cd missions && python check_headless.py      # needs MOOS-IvP on PATH
  ```
- Keep `docs/` in step with any change users can see.
- Read `CONTRIBUTING.md`; contributions are made under its terms.
