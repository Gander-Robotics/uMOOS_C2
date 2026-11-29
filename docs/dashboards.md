# uDashFast: real-time controls

uDashFast (key `x`) is a panel of controls built from `dash =` lines in
the uMOOS_C2 block. Each line is one control on one row, in file order.
Use it for the handful of values an operator nudges during a run: speed,
heading, survey spacing, a mode.

Every control has three parts:

1. a **type**;
2. the **variable(s) it publishes to**;
3. the **variable it tracks**.

The tracked value is shown under the control. Every control has a capture
button that copies the tracked value into the control without posting,
so a change starts from the vehicle's real state, not from wherever the
slider was left. uDashFast has no display-only widgets; watch values in
the Scope and in uGraphViz.

## Example

```
dash = type=slider, label=Speed,          var=SURVEY_UPDATE:WAYPOINT_UPDATE:LOITER_UPDATE, val=speed=$[VAL], source=NAV_SPEED, min=0.5, max=3, step=0.1, init=2, units=m/s
dash = type=dial,   label=Heading,        var=HEADING_UPDATE, val=heading=$[VAL], source=NAV_HEADING, min=0, max=360, step=1, wrap=true
dash = type=slider, label=Lane spacing,   var=SURVEY_UPDATE, val=lane_width=$[VAL], merge=true, base={points=format=lawnmower,label=A,x=0,y=-100,width=200,height=100,lane_width=20,rows=east-west,degs=0}, source=SURVEY_UPDATE, sub_var=lane_width, min=5, max=60, step=1
dash = type=toggle, label=Loiter clockwise, var=LOITER_UPDATE, val=clockwise=$[VAL], source=LOITER_UPDATE, sub_var=clockwise
dash = type=slider, label=Speed (shoreside), var=SPEED_UPDATE_$[UP_VNAME], val=speed=$[VAL], source=special@NODE_REPORT, sub_var=SPD, name=active, min=0, max=3, step=0.1
dash = type=select, label=Mission,        var=MISSION, options=survey:loiter, source=MISSION
dash = type=text,   label=Raw update,     var=SURVEY_UPDATE, source=SURVEY_UPDATE
dash = type=button, label=ALL STOP,       var=DEPLOY, val=false
```

## Keys

| Key | Meaning |
|---|---|
| `type` | `slider` `dial` `number` `text` `toggle` `select` post the control's value; `button` posts its `val` as given; `plugin` loads a plugin ([plugins.md](plugins.md)) |
| `label` | Text beside the control |
| `var` | The variable to publish to. `A:B:C` sends the same value to each, so one speed slider can feed every behavior that has a speed. `$[UP_VNAME]` is the active vehicle |
| `val` | The value template; `$[VAL]` is the control's value (default `$[VAL]`). For a button, the literal value |
| `source` | The tracked variable |
| `sub_var` | One `k=v` field of the tracked string (`source=SURVEY_UPDATE, sub_var=lane_width`) |
| `source=special@NODE_REPORT, sub_var=SPD, name=abe` | A field of one vehicle's node report. `name=active` follows the vehicle selected on the map |
| `merge`, `base` | `merge=true` reposts the last full value of `var` with only the `val` fields replaced, for updates that must arrive whole (a lawnmower `points=` spec). The base is the newest value of `var` that carries those fields; `base=` is used before any has been seen |
| `min` `max` `step` `init` | Numeric range, step and starting value |
| `wrap` | `wrap=true` makes a dial circular (headings) |
| `units` | Shown with the value |
| `on`, `off` | The values a toggle posts (default `true` / `false`) |
| `options` | Select choices, `a:b:c` |
| `send=live` | Sliders and dials post while moving instead of on release |
| `confirm` | `confirm=true` asks before posting |

Commas inside braces do not split the line, so `base={...}` is one value.

## Behavior

- Sliders and dials post on release unless `send=live`. Number controls
  post on each `+` / `-` and on Enter.
- Every post goes through the server like a button press: macros
  expanded, value typed (numbers as doubles), merged when asked, logged
  with the device that sent it, and refused for observers.
- A dial shows the tracked value as a tick, so the commanded and actual
  headings are visible together.
- On touch devices, sliders and dials guard against accidental changes
  (see [network.md](network.md#phones-and-tablets)).

### Merging, step by step

A BHV_Waypoint lawnmower must arrive whole:
`points=format=lawnmower,x=,y=,width=,height=,lane_width=,degs=...`. With
`merge=true`:

1. A button posts the whole survey once (or `base=` provides it).
2. The lane-spacing slider posts the same string with only `lane_width`
   changed.
3. A rotation dial then changes only `degs`, keeping the new spacing.
4. A right-click context with `merge=true` moves `x,y`, keeping both.

A `speed=` post to the same variable is never taken as the base for a
geometry edit. A merge with nothing to merge into is refused with
"nothing to merge into"; post the whole value first or add `base=`.

## When a line is not enough

A form that builds one message from several fields, a preview of what
will be sent, or a Send button needs a plugin. A plugin takes one
`dash = type=plugin, ...` line and fills its row with a grid of controls.
See [plugins.md](plugins.md).
