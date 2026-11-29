# uGraphViz: graphs

uGraphViz (key `V`) shows graphs built from `graph =` lines in the
uMOOS_C2 block. Graphs are configured per mission; the page has nothing to
add or remove them.

- A **time graph** plots any number of series against mission time.
- A **state-space graph** (`type=ss`) plots one series against another,
  for example a track in x and y.

## Example

```
graph = title=Speed,   vars=NAV_SPEED:DESIRED_SPEED, ylim=0:3, window=120, units=m/s, labels=nav:cmd
graph = title=Heading, vars=NAV_HEADING:DESIRED_HEADING, ylim=0:360, window=120, units=deg
graph = title=Depth,   vars=NAV_DEPTH, invert=true
graph = type=ss, title=Track (x,y), x=NAV_X, y=NAV_Y, equal=true, window=600
graph = title=Speed,   series={source=special@NODE_REPORT, sub_var=SPD, name=abe, label=abe}, series={source=special@NODE_REPORT, sub_var=SPD, name=ben, label=ben}, ylim=0:3

history_seconds = 1800      // how long the shoreside keeps each series
history_points  = 5000      // points per series before the oldest half is reduced to min/max buckets
history_file    = default   // /tmp/umoos_c2/history_<community>_<port>.json; off to disable
```

## Keys

| Key | Meaning |
|---|---|
| `title` | Graph title |
| `type` | `ss` for state space; omitted for a time graph |
| `vars` | Plain variables, `A:B:C` |
| `series={...}` | One series from a tracked variable (repeatable): `source=`, `sub_var=` for a `k=v` field, `special@NODE_REPORT` with `sub_var=` and `name=` for one vehicle's node report field, and an optional `label=` |
| `x`, `y` | The two series of a state-space graph; a variable name or `{...}` like `series` |
| `labels`, `colors` | Legend labels and colors, `a:b:c`, in series order |
| `units` | Y-axis units |
| `ylim`, `xlim` | Fixed axis range, `min:max` |
| `window` | The rolling time window in seconds |
| `invert` | `invert=true` puts larger values lower, for depth |
| `equal` | `equal=true` keeps equal x and y scales on a state-space graph |

`series={...}` and `x=` / `y=` use the same tracked-variable descriptor as
`dash` lines, which is how a shoreside graphs one vehicle's speed from its
node reports. `umoos_c2/tracked.py` holds the registry of `special@`
sources; NODE_REPORT is the first.

## In the panel

- While Live, the x window rolls (30 s to 30 min, or all of it).
- Drag on a graph to zoom; the wheel zooms at the cursor; type from/to as
  seconds or m:ss since start. Double-click or Live to follow again.
- Y is automatic unless `ylim` or the two y boxes set it.
- State-space graphs pair each y sample with the nearest earlier x sample
  within 2 s, fade with age, and mark the current point.
- Every graph has a CSV button.

## History

The server keeps the history, not the browser. It saves it to the history
file every 15 s and reloads what is still inside the window when it
restarts, so restarting uMOOS_C2 or reloading the page does not empty the
graphs. A browser that opens the panel gets a reduced snapshot (min and max
per bucket, so spikes survive) and new points in every frame after that.
