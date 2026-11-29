# Run

## In a mission

uMOOS_C2 replaces pMarineViewer on the shoreside. In the Antler block:

```
Run = uMOOS_C2 @ NewConsole = false
```

and rename the viewer's configuration block:

```
ProcessConfig = uMOOS_C2
{
  AppTick   = 10
  CommsTick = 20
  // the existing pMarineViewer lines, unchanged
}
```

The existing block works as it is. Lines that only shaped pMarineViewer's
window are accepted and listed as superseded in the uMOOS_C2 appcast. New
keys are in [configure.md](configure.md). Use `CommsTick = 20`: pymoos2
does one round trip per tick, and at 4 Hz node reports arrive in bursts.

When uMOOS_C2 starts, it opens the page in the default browser of that
machine at `http://localhost:8800`. `open_browser = false` or
`UMC2_NO_BROWSER=1` keeps it closed, and a Linux machine with no display
never tries. Other devices use the machine's address instead of
`localhost` (see [network.md](network.md)).

### Beside pMarineViewer

Both viewers can run in the same mission: uMOOS_C2 tags its realmcast
requests with its own client name. If another app already publishes the
mission hash, set `mission_hash_var = off` and `mhash_short_var = off` in
the uMOOS_C2 block.

### Command-line use

```
uMOOS_C2 mission.moos [alias]           how pAntler runs it
uMOOS_C2 mission.moos --alias=uMOOS_C2b
uMOOS_C2 -e                             example configuration block
uMOOS_C2 -i                             subscriptions and publications
uMOOS_C2 -h                             all options
```

## Example missions

Each one is launched from its own folder; `missions/README` has the full
testing guide.

| Mission | What it shows |
|---|---|
| `01_alpha_swap` | The stock MOOS-IvP s1_alpha mission with pMarineViewer replaced. Compatibility and the superseded-key report |
| `02_c2_single` | One vehicle, one community, the whole viewer vocabulary, and the `lawnmower_survey` plugin. The quickest place to try everything |
| `03_c2_shoreside` | The field topology: vehicle and shoreside communities over pShare. `--amt=2` adds a second vehicle for the per-vehicle features |

```
cd missions/02_c2_single && ./launch.sh 4        # time warp 4
```

The launch scripts take `--web=<port>`, `--password=<str>` (the operator
password for other devices) and `--pmv` (also run pMarineViewer). `q` in
uMAC stops the mission. A launcher refuses to start when its MOOSDB,
pShare or web ports are already held by another mission.

## Survey mode

`uMOOS_C2 --survey` runs the map with no MOOSDB, to lay out points,
seglists, polygons and circles and copy them as text:

```
uMOOS_C2 --survey                          # pick a place with Go to, then set the origin
uMOOS_C2 --survey targ_shoreside.moos      # origin, basemaps and images from the mission
uMOOS_C2 --survey --origin=42.358456,-71.087589 [--web=8801]
```

The origin for local x/y is the mission's LatOrigin/LongOrigin, else
`--origin`, else "Set origin here" in the right-click menu. Moving the
origin later keeps the shapes' lat/lon and changes their local x/y. The
port is `web_port` or the next free one after it. Nothing is posted and
nothing is written to disk; every connected browser sees the same shapes.
The same Survey panel is in the top bar during a mission.

- **New shape:** `Point`, `Seglist`, `Polygon` or `Circle` in the panel,
  or the `Survey: ... here` entries in the right-click menu. Click to add
  vertices; Enter, Done or a double-click finishes; Backspace removes the
  last vertex; Esc cancels. A circle is its center, then a click for the
  radius. The bar under the map shows vertices, length, area, and the
  current leg's length and bearing.
- **Edit:** select a shape on the map or in the list. Drag a vertex; drag
  or click a midpoint to insert one; right-click a vertex to delete it;
  drag the center handle to move the shape; drag the square handle to
  resize a circle. The panel adds label, color, radius, rotate, scale,
  reverse, duplicate, and a vertex table that takes typed local x/y or
  lat/lon. Snap rounds vertices to a local grid of 0.1 to 50 m.
- **Copy:** the text window holds every visible shape, or only the
  selected one, in one of four forms:

  | Form | Example |
  |---|---|
  | MOOS | `polygon = pts={-140.68,120.69:-27.01,141.24:73.65,-80.13},label=A` |
  | VIEW_* | `VIEW_SEGLIST = pts={194.27,151.22:239.11,32.97},label=B,edge_color=orange` |
  | CSV | `label,kind,index,lat,lon,local_x,local_y,radius_m`, one row per vertex |
  | GeoJSON | a FeatureCollection; a circle is a Point with `radius_m` |

  MOOS and VIEW_* need an origin; CSV and GeoJSON work without one.

## Using the page

**Top bar.** Panels: Infocast (appcasts and realmcasts, in events,
streaming or paused mode), Scope, Commander (the `cmd` folio;
shift-click sends a test post), uDashFast, uGraphViz, Survey, uPokeDB, Log
(connected clients and every post), Layers, and `?` (keys, macros, the
operator URL and a QR code). The role badge shows whether this device is
an operator or an observer.

**Map.**

- Plain click selects a vehicle or opens the inspector for a shape (its
  raw spec). It never posts.
- Right click, long press, or Alt with either button pins the point and
  opens the context menu: copy lat/lon, copy local x/y, center here, drop
  point, poke here, then every configured context, then what plugins
  capture from the map. Picking a context fills its macros from the pinned
  point and posts.
- Contexts that draw (`$[SEGLIST]`, `$[POLYGON]`, `$[RADIUS]`) take clicks
  first; the bar under the map shows the exact post as you draw, and Post,
  Enter or a double-click sends it.
- Drag, wheel and pinch pan and zoom; arrow keys pan.

**View bar** (top left): `Origin` centers on LatOrigin/LongOrigin;
`Me` centers on this device; `Fleet` fits every vehicle; `All` fits
vehicles and shapes; `Go to` takes a typed position; `Follow` cycles off,
active vehicle, fleet and device.

`Go to` (also `L`, or a click on the cursor readout) reads
`42.3584, -71.0876`, hemisphere letters before or after
(`42.3584N, 71.0876W`), degrees and decimal minutes (`42 21.504N, 71 05.256W`),
degrees, minutes and seconds (`42°21'30.2"N 71°5'15.4"W`), `lat=,lon=`,
and local meters (`local 120,-40`, `x=120,y=-40`). It shows what it read
as you type.

`Me` uses the browser's location, which browsers allow only on https or
localhost. Elsewhere it uses `device_position_var`, a MOOS variable
carrying `lat=,lon=` (for example a shoreside GPS).

**Under the map**, as in pMarineViewer: readout boxes for the active
vehicle, the cursor's lat/lon, local x/y, and range and bearing from the
active vehicle and the last click; a scope line; the buttons.

**Sizes and theme.** Panes have drag handles (double-click resets). `◐`
or `l` flips between the dark and light palettes. Each device remembers
its own sizes and theme.

## Keys

pMarineViewer's keys do the same things here, including arrow panning,
layer toggles, vehicle and trail sizing, scope, and infocast refresh. The
full list is under `?`. The exceptions:

| Key | pMarineViewer | uMOOS_C2 |
|---|---|---|
| `f` | full screen | fit the fleet (full screen is the browser's) |
| `l` | infocast layout | light/dark theme |
| `V` | vector labels | uGraphViz |
| `Ctrl+R` | clear last drop point | browser reload; use `R` |

Added: `x` uDashFast, `z` fit everything, `F` cycle follow, `D` center on
this device, `L` go to a position, `0` mission origin, `3` the 3D view
(when `scene3d` is configured), Esc cancels drawing and unpins.

## HTTP API

| Endpoint | |
|---|---|
| `GET /api/state` | Latest vehicles and shapes as JSON |
| `GET /api/config` | The configuration the page receives at connect time |
| `GET /api/clients` | Connected browsers and their roles |
| `GET /api/oplog` | The operator log |
| `POST /api/poke` | `{"var": ..., "value": ...}`; operator only (a local caller, or `?token=` / `X-Operator-Token` with the operator password) |

## Troubleshooting

| Symptom | Look at |
|---|---|
| A line seems to have no effect | The uMOOS_C2 appcast lists every unhandled, bad or superseded line |
| uMOOS_C2 does not start under pAntler | Run `uMOOS_C2 targ_shoreside.moos` by hand, or set `PYMOOS2_LAUNCH_LOG=/tmp/umc2.log` |
| "web server failed to start" in the appcast | Another uMOOS_C2 or mission holds the port; set `web_port` |
| A context or button posts but the helm ignores it | The variable must match the behavior's `updates=` line; on a shoreside it needs the vehicle suffix and a uFldShoreBroker bridge |
| Updates sent before DEPLOY do nothing | pHelmIvP drops behavior updates while it is PARK |
| A device cannot post | It is an observer; see [network.md](network.md) |
| No map, only a gray background | The server has no internet and no cached tiles for this area |
